import { NextResponse } from 'next/server';
import { markReady } from '@/lib/kitchen';

// Open on the public demo by design: anyone can press "Done". Personal details are masked.
export async function PATCH(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  try {
    if (!(await markReady(id))) {
      return NextResponse.json({ error: 'No open order with that id' }, { status: 404 });
    }
    return new NextResponse(null, { status: 204 });
  } catch (error) {
    console.error(error);
    return NextResponse.json({ error: "Couldn't update the order" }, { status: 500 });
  }
}
