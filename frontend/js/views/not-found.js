import { h } from '../dom.js';
import { stateBlock } from '../ui.js';

export async function mount(ctx) {
  ctx.root.append(
    stateBlock({
      iconName: 'search',
      title: 'Nie znaleziono strony',
      text: 'Ten adres nie istnieje. Wróć do swoich przepisów.',
      actions: [h('a', { class: 'btn btn--primary', href: '#/' }, 'Przejdź do przepisów')],
    }),
  );
}
