import { NextResponse } from 'next/server';
import { openTickets } from '@/lib/kitchen';

// Always read fresh: the kitchen screen polls this every few seconds.
export const dynamic = 'force-dynamic';

export async function GET() {
  try {
    return NextResponse.json(await openTickets(), { headers: { 'Cache-Control': 'no-store' } });
  } catch (error) {
    console.error(error);
    return NextResponse.json({ error: "Couldn't load orders" }, { status: 500 });
  }
}
