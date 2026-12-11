'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { formatMoney, menu } from '@/lib/forno';
import type { Ticket } from '@/lib/kitchen';
import { cn } from '@/lib/shadcn/utils';

const POLL_MS = 3000;

const FLAG_LABELS: Record<Ticket['flags'][number]['reason'], string> = {
  allergy: 'Allergy',
  special_request: 'Special request',
  callback: 'Call back before cooking',
};

function minutesAgo(iso: string, now: number): string {
  const minutes = Math.floor((now - new Date(iso).getTime()) / 60_000);
  return minutes < 1 ? 'just now' : `${minutes} min ago`;
}

function TicketCard({ ticket, now, onDone }: { ticket: Ticket; now: number; onDone: () => void }) {
  const isCallback = ticket.flags.some((flag) => flag.reason === 'callback');
  return (
    <article
      className={cn(
        'bg-card flex flex-col rounded-lg border p-5 shadow-sm',
        ticket.flags.length > 0 && 'border-primary border-2'
      )}
    >
      <header className="flex items-baseline justify-between gap-3">
        <span className="font-mono text-xl font-bold">{ticket.orderNumber}</span>
        <span className="text-muted-foreground text-xs">{minutesAgo(ticket.createdAt, now)}</span>
      </header>
      <p className="mt-1 text-sm">
        <span className="font-semibold">{ticket.customer}</span>
        {isCallback && <span className="text-muted-foreground"> · {ticket.callbackNumber}</span>}
      </p>

      {ticket.flags.map((flag, index) => (
        <div key={index} className="bg-primary/10 text-primary mt-3 rounded-md p-2 text-sm">
          <span className="font-semibold">⚑ {FLAG_LABELS[flag.reason]}</span>
          <p className="text-foreground mt-0.5">{flag.note}</p>
        </div>
      ))}

      <ul className="mt-4 flex-1 space-y-2">
        {ticket.lines.map((line, index) => (
          <li key={index}>
            <p className="font-semibold">
              {line.quantity} × {line.name}
              {line.size && (
                <span className="text-muted-foreground font-normal"> · {line.size}</span>
              )}
            </p>
            {line.details.length > 0 && (
              <p className="text-muted-foreground text-sm">{line.details.join(' · ')}</p>
            )}
          </li>
        ))}
      </ul>

      <footer className="mt-5 flex items-center justify-between border-t pt-4">
        <span className="text-muted-foreground text-sm tabular-nums">
          {formatMoney(ticket.totalCents)}
        </span>
        <Button onClick={onDone} className="rounded-full px-6 font-semibold">
          Done
        </Button>
      </footer>
    </article>
  );
}

/** Open orders, refreshed every 3 seconds. "Done" marks an order ready and removes it. */
export function KitchenBoard() {
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [error, setError] = useState(false);
  const [now, setNow] = useState(() => Date.now());

  const load = useCallback(async () => {
    try {
      const response = await fetch('/api/orders', { cache: 'no-store' });
      if (!response.ok) throw new Error(String(response.status));
      setTickets(await response.json());
      setError(false);
    } catch {
      setError(true); // keep showing the last tickets we had
    }
    setNow(Date.now());
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  async function markDone(id: string) {
    setTickets((current) => current?.filter((ticket) => ticket.id !== id) ?? null);
    await fetch(`/api/orders/${id}`, { method: 'PATCH' });
    load();
  }

  return (
    <main className="mx-auto max-w-6xl px-5 py-10 md:px-8">
      <header className="mb-8 flex flex-wrap items-baseline justify-between gap-3 border-b pb-6">
        <div>
          <h1 className="text-primary font-serif text-4xl font-semibold italic">
            {menu.restaurant.name} · Kitchen
          </h1>
          <p className="text-muted-foreground mt-1 text-sm">
            Orders placed by voice appear here within a few seconds.
          </p>
        </div>
        <Link href="/" className="text-sm underline underline-offset-2">
          Place an order
        </Link>
      </header>

      {error && (
        <p className="text-destructive mb-4 text-sm">
          Can&apos;t reach the order system. Retrying…
        </p>
      )}

      {tickets === null ? (
        <p className="text-muted-foreground">Loading orders…</p>
      ) : tickets.length === 0 ? (
        <p className="text-muted-foreground rounded-lg border border-dashed p-10 text-center">
          No open orders. Place one by voice from the{' '}
          <Link href="/" className="underline underline-offset-2">
            ordering page
          </Link>
          .
        </p>
      ) : (
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {tickets.map((ticket) => (
            <TicketCard
              key={ticket.id}
              ticket={ticket}
              now={now}
              onDone={() => markDone(ticket.id)}
            />
          ))}
        </div>
      )}
    </main>
  );
}
