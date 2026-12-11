'use client';

import { type OrderSummary, formatMoney } from '@/lib/forno';
import { cn } from '@/lib/shadcn/utils';

const STATUS_LABELS: Record<OrderSummary['status'], string> = {
  draft: 'Building your order',
  read_back: 'Confirming your order',
  submitted: 'Sent to the kitchen',
};

const FLAG_LABELS: Record<OrderSummary['flags'][number]['reason'], string> = {
  allergy: 'Allergy note for the kitchen',
  special_request: 'Special request for the kitchen',
  callback: 'A staff member will call you back',
};

export function parseOrder(value: string | undefined): OrderSummary | null {
  if (!value) return null;
  try {
    return JSON.parse(value) as OrderSummary;
  } catch {
    return null;
  }
}

/** The order as the agent's tools hold it. */
export function OrderPanel({ order }: { order: OrderSummary | null }) {
  if (!order || order.lines.length === 0) {
    return (
      <div className="text-muted-foreground rounded-lg border border-dashed p-5 text-center text-sm">
        Your order will appear here as you speak.
      </div>
    );
  }

  const submitted = order.status === 'submitted';
  return (
    <div
      className={cn(
        'bg-card rounded-lg border p-5',
        submitted && 'border-olive bg-olive/5 border-2'
      )}
    >
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="font-serif text-lg font-semibold">Your order</h3>
        <span
          className={cn(
            'text-xs font-semibold tracking-wider uppercase',
            submitted ? 'text-olive' : 'text-muted-foreground'
          )}
        >
          {STATUS_LABELS[order.status]}
        </span>
      </div>

      {submitted && order.order_number && (
        <p className="mt-2 text-sm">
          Order number <span className="font-mono text-base font-bold">{order.order_number}</span>
        </p>
      )}

      <ul className="mt-4 space-y-3">
        {order.lines.map((line, index) => {
          const details = [
            ...line.modifiers,
            ...line.removals.map((removal) => `no ${removal}`),
            ...(line.notes ? [`“${line.notes}”`] : []),
          ];
          return (
            <li key={index} className="text-sm">
              <div className="flex justify-between gap-3">
                <span>
                  <span className="font-semibold">{line.quantity} ×</span> {line.name}
                  {line.size && <span className="text-muted-foreground"> · {line.size}</span>}
                </span>
                <span className="tabular-nums">{formatMoney(line.total_cents)}</span>
              </div>
              {details.length > 0 && (
                <p className="text-muted-foreground mt-0.5 pl-5">{details.join(' · ')}</p>
              )}
            </li>
          );
        })}
      </ul>

      {order.flags.map((flag, index) => (
        <p key={index} className="text-primary mt-3 text-sm font-medium">
          ⚑ {FLAG_LABELS[flag.reason]}
        </p>
      ))}

      <dl className="mt-4 space-y-1 border-t pt-3 text-sm tabular-nums">
        <div className="text-muted-foreground flex justify-between">
          <dt>Subtotal</dt>
          <dd>{formatMoney(order.subtotal_cents)}</dd>
        </div>
        <div className="text-muted-foreground flex justify-between">
          <dt>Tax</dt>
          <dd>{formatMoney(order.tax_cents)}</dd>
        </div>
        <div className="flex justify-between font-semibold">
          <dt>Total</dt>
          <dd>{formatMoney(order.total_cents)}</dd>
        </div>
      </dl>
    </div>
  );
}
