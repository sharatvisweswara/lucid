const MATCH_SELECTOR = "mark.reader-find-match";

export function clearReaderFindMatches(root: HTMLElement) {
  for (const match of root.querySelectorAll<HTMLElement>(MATCH_SELECTOR)) {
    match.replaceWith(document.createTextNode(match.textContent ?? ""));
  }
  root.normalize();
}

export function markReaderFindMatches(root: HTMLElement, query: string): HTMLElement[] {
  clearReaderFindMatches(root);
  const needle = query.trim();
  if (!needle) return [];

  const matches: HTMLElement[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      return node.parentElement?.closest("script, style")
        ? NodeFilter.FILTER_REJECT
        : NodeFilter.FILTER_ACCEPT;
    },
  });
  const textNodes: Text[] = [];
  let node: Node | null;
  while ((node = walker.nextNode())) textNodes.push(node as Text);

  const escapedNeedle = needle.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const expression = new RegExp(escapedNeedle, "gi");
  for (const textNode of textNodes) {
    const text = textNode.data;
    expression.lastIndex = 0;
    let match: RegExpExecArray | null;
    let cursor = 0;
    let fragment: DocumentFragment | null = null;
    while ((match = expression.exec(text))) {
      fragment ??= document.createDocumentFragment();
      if (match.index > cursor) fragment.append(text.slice(cursor, match.index));
      const mark = document.createElement("mark");
      mark.className = "reader-find-match";
      mark.textContent = match[0];
      fragment.append(mark);
      matches.push(mark);
      cursor = match.index + match[0].length;
    }
    if (fragment) {
      if (cursor < text.length) fragment.append(text.slice(cursor));
      textNode.replaceWith(fragment);
    }
  }
  return matches;
}
