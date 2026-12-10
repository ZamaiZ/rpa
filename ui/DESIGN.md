# Design do painel

- Grafite quase monocromático (oklch, matiz ~255, croma <= 0.012). Cor só para status.
- Status: pares `*-soft` (superfície) + `*-text`, com ícone ou rótulo. Incerto = azul-petróleo, borda tracejada, ícone "?".
- Vidro: `.glass` (cards), `.glass-strong` (sidebar, popover, diálogo), `.surface-read` (logs e tabelas densas, quase opaco). Sem vidro aninhado.
- Tipografia: Manrope (texto, 14px) e Geist Mono (`.num`: números, datas, logs).
- Atalhos: `Ctrl+B` recolhe a sidebar (`mega-sidebar`), `Ctrl+Alt+T` alterna o tema (`mega-theme`: light, dark, system). Ignorados em campos de texto.
- Tokens em `src/index.css`. Primitivos em `src/components/ui`.
