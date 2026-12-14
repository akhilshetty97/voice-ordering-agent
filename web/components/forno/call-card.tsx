'use client';

import { type RefObject, useEffect, useState } from 'react';
import { ConnectionState } from 'livekit-client';
import {
  useAgent,
  useSessionContext,
  useSessionMessages,
  useVoiceAssistant,
} from '@livekit/components-react';
import { AgentAudioVisualizerBar } from '@/components/agents-ui/agent-audio-visualizer-bar';
import { AgentChatTranscript } from '@/components/agents-ui/agent-chat-transcript';
import { AgentControlBar } from '@/components/agents-ui/agent-control-bar';
import { OrderPanel, parseOrder } from '@/components/forno/order-panel';
import { Button } from '@/components/ui/button';
import type { OrderSummary } from '@/lib/forno';

// On LiveKit Cloud's free plan the agent sleeps when idle; waking it takes 10-20 seconds.
const WAKING_UP_AFTER_MS = 3000;

const AGENT_STATUS: Record<string, string> = {
  listening: 'Listening',
  thinking: 'Thinking',
  speaking: 'Speaking',
};

function useWakingUp(waiting: boolean): boolean {
  const [wakingUp, setWakingUp] = useState(false);
  useEffect(() => {
    if (!waiting) {
      setWakingUp(false);
      return;
    }
    const timer = setTimeout(() => setWakingUp(true), WAKING_UP_AFTER_MS);
    return () => clearTimeout(timer);
  }, [waiting]);
  return wakingUp;
}

const PASSCODE_KEY = 'forno-lupo-passcode';

/** Browser errors from asking for the microphone, in words the caller can act on. */
function startErrorMessage(error: unknown): string {
  if (!(error instanceof Error)) return "Couldn't start the call.";
  if (error.name === 'NotAllowedError') {
    return (
      'Your browser blocked the microphone. Allow microphone access for this site and try ' +
      'again. If you opened this link inside an app like LinkedIn, open it in Safari or ' +
      'Chrome instead.'
    );
  }
  if (error.name === 'NotFoundError') {
    return 'No microphone was found. Connect one and try again.';
  }
  if (error.name === 'NotReadableError') {
    return 'Your microphone is being used by another app. Close it and try again.';
  }
  return error.message;
}

function BeforeCall({
  lastOrder,
  passcodeRef,
}: {
  lastOrder: OrderSummary | null;
  passcodeRef: RefObject<string>;
}) {
  const session = useSessionContext();
  const [passcode, setPasscode] = useState('');
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const connecting = starting || session.connectionState === ConnectionState.Connecting;

  useEffect(() => {
    // Remembered for this browser tab only, so a second call doesn't need it typed again.
    setPasscode(sessionStorage.getItem(PASSCODE_KEY) ?? '');
  }, []);

  async function startCall(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setStarting(true);
    passcodeRef.current = passcode.trim();
    try {
      await session.start();
      sessionStorage.setItem(PASSCODE_KEY, passcode.trim());
    } catch (startError) {
      // The room may already be connected (the token and the microphone are requested
      // together), so leave it: otherwise the agent joins and waits for a silent caller.
      session.end();
      setError(startErrorMessage(startError));
    } finally {
      setStarting(false);
    }
  }
  return (
    <div className="space-y-4">
      {/* After a call, keep showing what was ordered, with the order number. */}
      {lastOrder && lastOrder.lines.length > 0 && <OrderPanel order={lastOrder} />}
      <h2 className="font-serif text-2xl font-semibold">Order by voice</h2>
      <p className="text-muted-foreground text-sm leading-relaxed">
        Talk to our AI host to place a pickup order, just like calling the restaurant. Your order
        builds up here as you speak.
      </p>
      <p className="text-sm">
        Try: <em>“A medium Margherita with thin crust, and a Coke.”</em>
      </p>
      <form onSubmit={startCall} className="space-y-3">
        <label className="block text-sm font-medium" htmlFor="passcode">
          Demo passcode
        </label>
        <input
          id="passcode"
          type="password"
          autoComplete="off"
          value={passcode}
          onChange={(event) => setPasscode(event.target.value)}
          className="bg-background focus-visible:ring-ring w-full rounded-md border px-3 py-2 text-sm outline-none focus-visible:ring-2"
          placeholder="From the person who shared this demo"
          required
        />
        {error && (
          <p className="text-destructive text-sm" role="alert">
            {error}
          </p>
        )}
        <Button
          type="submit"
          size="lg"
          disabled={connecting || !passcode.trim()}
          className="w-full rounded-full font-semibold"
        >
          {connecting ? 'Connecting…' : 'Start call'}
        </Button>
      </form>
      <p className="text-muted-foreground text-xs leading-relaxed">
        You&apos;ll be asked for microphone access. Calls are transcribed and limited to 5 minutes.
        Use a made-up name and number if you like: no food will be cooked.
      </p>
    </div>
  );
}

function InCall({ order }: { order: OrderSummary | null }) {
  const session = useSessionContext();
  const agent = useAgent();
  const { state, audioTrack } = useVoiceAssistant();
  const { messages } = useSessionMessages(session);
  const [isChatOpen, setIsChatOpen] = useState(false);
  const wakingUp = useWakingUp(!agent.isConnected);

  let status = AGENT_STATUS[agent.state] ?? 'Connecting…';
  if (!agent.isConnected && wakingUp) {
    status = 'Waking up the kitchen… this can take up to 20 seconds';
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col items-center gap-3">
        <AgentAudioVisualizerBar
          size="md"
          barCount={5}
          state={state}
          audioTrack={audioTrack}
          className="h-24"
        />
        <p className="text-muted-foreground text-center text-sm" aria-live="polite">
          {status}
        </p>
      </div>

      <AgentControlBar
        variant="livekit"
        controls={{ leave: true, microphone: true, chat: true, camera: false, screenShare: false }}
        isChatOpen={isChatOpen}
        isConnected={session.isConnected}
        onDisconnect={session.end}
        onIsChatOpenChange={setIsChatOpen}
      />

      <OrderPanel order={order} />

      {isChatOpen && (
        <div className="h-72 overflow-hidden rounded-lg border">
          <AgentChatTranscript agentState={agent.state} messages={messages} className="h-full" />
        </div>
      )}
    </div>
  );
}

export function CallCard({ passcodeRef }: { passcodeRef: RefObject<string> }) {
  const session = useSessionContext();
  const agent = useAgent();
  // The agent publishes the order as an attribute after every tool call.
  const order = parseOrder(agent.attributes?.order);
  const orderJson = agent.attributes?.order;
  const [lastOrder, setLastOrder] = useState<OrderSummary | null>(null);

  useEffect(() => {
    // Remember the latest order: the agent's attributes are gone once the call ends.
    if (orderJson) setLastOrder(parseOrder(orderJson));
  }, [orderJson]);

  return (
    <div className="bg-card rounded-xl border p-6 shadow-sm">
      {session.isConnected ? (
        <InCall order={order} />
      ) : (
        <BeforeCall lastOrder={lastOrder} passcodeRef={passcodeRef} />
      )}
    </div>
  );
}
