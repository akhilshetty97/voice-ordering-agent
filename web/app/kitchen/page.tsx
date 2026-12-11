import type { Metadata } from 'next';
import { KitchenBoard } from '@/components/forno/kitchen-board';

export const metadata: Metadata = { title: 'Kitchen · Forno Lupo' };

export default function KitchenPage() {
  return <KitchenBoard />;
}
