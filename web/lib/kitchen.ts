import 'server-only';
import { neon } from '@neondatabase/serverless';
import { menu } from '@/lib/forno';

/** One open order as the kitchen screen shows it. Personal details are already masked. */
export type Ticket = {
  id: string;
  orderNumber: string;
  customer: string; // first name only
  callbackNumber: string; // "•••• 1081"
  totalCents: number;
  createdAt: string;
  readyAt: string;
  flags: { reason: 'allergy' | 'special_request' | 'callback'; note: string }[];
  lines: { quantity: number; name: string; size: string | null; details: string[] }[];
};

type OrderRow = {
  id: string;
  short_number: string;
  customer_name: string;
  callback_number: string;
  total_cents: number;
  flags: { reason: Ticket['flags'][number]['reason']; note: string }[];
  created_at: string;
  ready_at: string;
  lines: {
    item_id: string;
    item_name: string;
    size_id: string;
    modifier_ids: string[];
    removals: string[];
    quantity: number;
    notes: string;
  }[];
};

function database() {
  const url = process.env.DATABASE_URL;
  if (!url) throw new Error('DATABASE_URL is not set');
  return neon(url);
}

// Option id -> name ("thin" -> "Thin crust"), from the same menu the agent uses.
const MODIFIER_NAMES = new Map(
  Object.values(menu.modifier_groups).flatMap((group) =>
    group.options.map((option) => [option.id, option.name] as const)
  )
);

/** The demo is public, so phone numbers only show their last 4 digits. */
export function maskPhoneNumber(number: string): string {
  const digits = number.replace(/\D/g, '');
  return `•••• ${digits.slice(-4)}`;
}

/** Flag notes are written by the LLM and may contain a phone number: mask any. */
export function maskNumbersInText(text: string): string {
  return text.replace(/\+?\(?\d[\d\s().-]{5,}\d/g, (match) => maskPhoneNumber(match));
}

function toTicket(row: OrderRow): Ticket {
  return {
    id: row.id,
    orderNumber: row.short_number,
    customer: row.customer_name.trim().split(/\s+/)[0],
    callbackNumber: maskPhoneNumber(row.callback_number),
    totalCents: row.total_cents,
    createdAt: row.created_at,
    readyAt: row.ready_at,
    flags: row.flags.map((flag) => ({ reason: flag.reason, note: maskNumbersInText(flag.note) })),
    lines: row.lines.map((line) => {
      const item = menu.items.find((menuItem) => menuItem.id === line.item_id);
      const size =
        item && item.sizes.length > 1 ? item.sizes.find((s) => s.id === line.size_id) : null;
      return {
        quantity: line.quantity,
        name: line.item_name,
        size: size ? size.name : null,
        details: [
          ...line.modifier_ids.map((id) => MODIFIER_NAMES.get(id) ?? id),
          ...line.removals.map((removal) => `NO ${removal}`),
          ...(line.notes ? [`“${line.notes}”`] : []),
        ],
      };
    }),
  };
}

/** Orders waiting to be made: callback requests first (call before cooking), then newest. */
export async function openTickets(): Promise<Ticket[]> {
  const rows = (await database()`
    select o.id, o.short_number, o.customer_name, o.callback_number, o.total_cents, o.flags,
           o.created_at, o.ready_at,
           coalesce(
             json_agg(
               json_build_object(
                 'item_id', l.item_id, 'item_name', l.item_name, 'size_id', l.size_id,
                 'modifier_ids', l.modifier_ids, 'removals', l.removals,
                 'quantity', l.quantity, 'notes', l.notes)
               order by length(l.line_id), l.line_id
             ) filter (where l.line_id is not null),
             '[]'
           ) as lines
    from orders o
    left join order_lines l on l.order_id = o.id
    where o.status = 'submitted'
    group by o.id
    order by o.flags @> '[{"reason": "callback"}]' desc, o.created_at desc
    limit 50
  `) as OrderRow[];
  return rows.map(toTicket);
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Mark an order done (status "ready"). Returns false if there was no open order. */
export async function markReady(id: string): Promise<boolean> {
  if (!UUID.test(id)) return false;
  const rows = await database()`
    update orders set status = 'ready' where id = ${id} and status = 'submitted' returning id
  `;
  return rows.length > 0;
}
