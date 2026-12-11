import { NextResponse } from 'next/server';
import { AccessToken, RoomAgentDispatch, RoomConfiguration, TrackSource } from 'livekit-server-sdk';
import { createHash, randomUUID, timingSafeEqual } from 'node:crypto';
import { neon } from '@neondatabase/serverless';

// Hands the browser a short-lived pass into a new LiveKit room, with the agent dispatched
// into it. Every call costs LiveKit minutes and model usage, so this route is the gate:
// - a passcode, compared in constant time, only ever checked here on the server
// - wrong guesses are limited per visitor, so the passcode can't be brute-forced
// - calls are capped per visitor and per day, so even someone with the passcode can't
//   run up the bill
// - the browser chooses nothing: room name, identity and agent are all set here

const MAX_FAILED_ATTEMPTS = 5; // per visitor
const FAILED_ATTEMPTS_WINDOW = '15 minutes';
const MAX_CALLS_PER_VISITOR = 10; // per day
const MAX_CALLS_PER_DAY = 30; // for everyone together

export const dynamic = 'force-dynamic';

function sha256(value: string): Buffer {
  return createHash('sha256').update(value).digest();
}

/** Compare without leaking, through response time, how much of the guess was right. */
function passcodeMatches(given: string, expected: string): boolean {
  return timingSafeEqual(sha256(given), sha256(expected));
}

function visitorIp(request: Request): string {
  // On Vercel, x-forwarded-for is set by Vercel's edge and holds the real client address.
  return request.headers.get('x-forwarded-for')?.split(',')[0].trim() || 'unknown';
}

function refuse(message: string, status: number, retryAfterSeconds?: number) {
  const headers: Record<string, string> = { 'Cache-Control': 'no-store' };
  if (retryAfterSeconds) headers['Retry-After'] = String(retryAfterSeconds);
  return NextResponse.json({ error: message }, { status, headers });
}

export async function POST(request: Request) {
  const {
    DEMO_PASSCODE,
    DATABASE_URL,
    LIVEKIT_URL,
    LIVEKIT_API_KEY,
    LIVEKIT_API_SECRET,
    AGENT_NAME,
  } = process.env;
  if (
    !DEMO_PASSCODE ||
    !DATABASE_URL ||
    !LIVEKIT_URL ||
    !LIVEKIT_API_KEY ||
    !LIVEKIT_API_SECRET ||
    !AGENT_NAME
  ) {
    console.error('/api/token is missing environment variables');
    return refuse('Calls are not available right now.', 503);
  }

  const body = await request.json().catch(() => null);
  const passcode = typeof body?.passcode === 'string' ? body.passcode.slice(0, 200) : '';
  // Hash the IP with the secret, so stored hashes can't be reversed into addresses.
  const ipHash = sha256(`${LIVEKIT_API_SECRET}:${visitorIp(request)}`).toString('hex');
  const sql = neon(DATABASE_URL);

  // Check the limits before the passcode, so a locked-out guesser learns nothing.
  // If the database can't be reached, refuse: better no calls than unlimited calls.
  let limits;
  try {
    [limits] = await sql`
      select
        count(*) filter (where ip_hash = ${ipHash} and not succeeded
                         and created_at > now() - ${FAILED_ATTEMPTS_WINDOW}::interval) as failed,
        count(*) filter (where ip_hash = ${ipHash} and succeeded
                         and created_at > now() - interval '1 day') as visitor_calls,
        count(*) filter (where succeeded and created_at > now() - interval '1 day') as all_calls
      from token_attempts
      where created_at > now() - interval '1 day'
    `;
  } catch (error) {
    console.error(error);
    return refuse('Calls are not available right now.', 503);
  }
  if (Number(limits.failed) >= MAX_FAILED_ATTEMPTS) {
    return refuse('Too many wrong passcodes. Try again in 15 minutes.', 429, 15 * 60);
  }
  if (Number(limits.visitor_calls) >= MAX_CALLS_PER_VISITOR) {
    return refuse("You've reached today's call limit for this demo.", 429, 60 * 60);
  }
  if (Number(limits.all_calls) >= MAX_CALLS_PER_DAY) {
    return refuse("The demo has reached today's call limit. Please try tomorrow.", 429, 60 * 60);
  }

  const succeeded = passcodeMatches(passcode, DEMO_PASSCODE);
  await sql`insert into token_attempts (ip_hash, succeeded) values (${ipHash}, ${succeeded})`;
  if (!succeeded) {
    return refuse('Wrong passcode.', 401);
  }

  // A new, unguessable room for every call, with our agent dispatched into it.
  const roomName = `forno-lupo-${randomUUID()}`;
  const token = new AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET, {
    identity: `caller-${randomUUID()}`,
    name: 'Caller',
    ttl: '10m', // only needed to join; the call itself is capped at 5 minutes by the agent
  });
  token.addGrant({
    room: roomName,
    roomJoin: true,
    canSubscribe: true,
    canPublish: true,
    canPublishSources: [TrackSource.MICROPHONE], // voice only: no camera or screen share
    canPublishData: true, // typed chat messages
  });
  token.roomConfig = new RoomConfiguration({
    agents: [new RoomAgentDispatch({ agentName: AGENT_NAME })],
  });

  return NextResponse.json(
    { serverUrl: LIVEKIT_URL, participantToken: await token.toJwt() },
    { headers: { 'Cache-Control': 'no-store' } }
  );
}
