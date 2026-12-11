import { CATEGORIES, type MenuItem, formatMoney, menu } from '@/lib/forno';

function Prices({ item }: { item: MenuItem }) {
  if (item.sizes.length === 1) {
    return <span className="tabular-nums">{formatMoney(item.sizes[0].price_cents)}</span>;
  }
  return (
    <span className="text-right text-sm tabular-nums">
      {item.sizes.map((size) => (
        <span key={size.id} className="ml-3 inline-block whitespace-nowrap">
          <span className="text-muted-foreground">{size.name.split(' ')[0]}</span>{' '}
          {formatMoney(size.price_cents)}
        </span>
      ))}
    </span>
  );
}

function Dish({ item }: { item: MenuItem }) {
  return (
    <li className={item.available ? '' : 'opacity-50'}>
      <div className="flex items-baseline gap-2">
        <span className="font-serif text-lg font-semibold">{item.name}</span>
        {!item.available && (
          <span className="text-primary text-xs font-semibold tracking-wider uppercase">
            Sold out
          </span>
        )}
        {/* dot leader between the name and the price */}
        <span className="border-foreground/25 mb-1 min-w-4 flex-1 border-b border-dotted" />
        <Prices item={item} />
      </div>
      <p className="text-muted-foreground mt-0.5 text-sm leading-snug">{item.description}</p>
    </li>
  );
}

export function MenuBoard() {
  return (
    <div className="space-y-10">
      {CATEGORIES.map((category) => (
        <section key={category.id} aria-labelledby={`menu-${category.id}`}>
          <h2
            id={`menu-${category.id}`}
            className="text-primary font-serif text-2xl font-semibold tracking-wide italic"
          >
            {category.title}
          </h2>
          {category.note && <p className="text-muted-foreground mt-1 text-sm">{category.note}</p>}
          <ul className="mt-4 space-y-4">
            {menu.items
              .filter((item) => item.category === category.id)
              .map((item) => (
                <Dish key={item.id} item={item} />
              ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
