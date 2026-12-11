import menuJson from './menu.json';

export type Size = { id: string; name: string; price_cents: number };

export type MenuItem = {
  id: string;
  name: string;
  category: string;
  description: string;
  sizes: Size[];
  allergens: string[];
  available: boolean;
};

export type Menu = {
  restaurant: { name: string; tagline: string; pickup_minutes: number };
  modifier_groups: Record<
    string,
    { name: string; options: { id: string; name: string; price_cents: number }[] }
  >;
  items: MenuItem[];
};

export const menu = menuJson as Menu;

/** The order as the agent publishes it after every tool call (tools.order_summary). */
export type OrderSummary = {
  status: 'draft' | 'read_back' | 'submitted';
  order_number: string | null;
  lines: {
    name: string;
    size: string | null;
    quantity: number;
    modifiers: string[];
    removals: string[];
    notes: string;
    total_cents: number;
  }[];
  flags: { reason: 'allergy' | 'special_request' | 'callback' }[];
  subtotal_cents: number;
  tax_cents: number;
  total_cents: number;
};

export const CATEGORIES = [
  {
    id: 'pizza',
    title: 'Pizze',
    note: 'Classic or thin crust, or gluten-free +$3.00. Extra toppings from $1.50.',
  },
  { id: 'pasta', title: 'Pasta', note: 'Add chicken or meatballs. Gluten-free pasta +$3.00.' },
  { id: 'starter', title: 'Antipasti', note: null },
  { id: 'dessert', title: 'Dolci', note: null },
  { id: 'drink', title: 'Bevande', note: null },
] as const;

export function formatMoney(cents: number): string {
  return `$${(cents / 100).toFixed(2)}`;
}
