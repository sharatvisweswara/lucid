import { useEffect, useRef, useState, type RefObject } from "react";
import { Icon } from "@/components/ui/icon";
import { clearReaderFindMatches, markReaderFindMatches } from "./readerFindMatches";

interface ReaderFindProps {
  contentRef: RefObject<HTMLElement | null>;
  contentKey: string;
}

export function ReaderFind({ contentRef, contentKey }: ReaderFindProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [matchCount, setMatchCount] = useState(0);
  const [activeIndex, setActiveIndex] = useState(0);
  const matchesRef = useRef<HTMLElement[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const root = contentRef.current;
    if (!root) return;
    const matches = markReaderFindMatches(root, query);
    matchesRef.current = matches;
    setMatchCount(matches.length);
    setActiveIndex((index) => (matches.length ? Math.min(index, matches.length - 1) : 0));
    return () => {
      clearReaderFindMatches(root);
    };
  }, [contentKey, contentRef, query]);

  useEffect(() => {
    const matches = matchesRef.current;
    for (const [index, match] of matches.entries()) {
      match.classList.toggle("reader-find-match-active", index === activeIndex);
    }
    matches[activeIndex]?.scrollIntoView?.({ block: "center", behavior: "smooth" });
  }, [activeIndex, matchCount]);

  const move = (direction: 1 | -1) => {
    if (!matchCount) return;
    setActiveIndex((index) => (index + direction + matchCount) % matchCount);
  };

  const close = () => {
    setIsOpen(false);
    setQuery("");
  };

  return (
    <div className="relative flex items-center">
      <button
        type="button"
        aria-label="Find in document"
        aria-expanded={isOpen}
        className="inline-flex items-center gap-1 font-label text-caption text-on-surface-variant hover:text-secondary"
        onClick={() => {
          setIsOpen(true);
          window.requestAnimationFrame(() => inputRef.current?.focus());
        }}
      >
        <Icon name="search" className="text-base" />
        Find
      </button>
      {isOpen && (
        <div className="absolute right-0 top-8 z-20 flex items-center gap-1 rounded-lg border border-outline-variant bg-surface-container-high p-1 shadow-lg">
          <input
            ref={inputRef}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                move(event.shiftKey ? -1 : 1);
              }
              if (event.key === "Escape") close();
            }}
            placeholder="Find in document"
            aria-label="Find text in document"
            className="w-40 bg-transparent px-2 py-1 font-body text-body-sm outline-none placeholder:text-on-surface-variant"
          />
          <span aria-live="polite" className="whitespace-nowrap px-1 font-label text-micro text-on-surface-variant">
            {query.trim() ? (matchCount ? `${activeIndex + 1} of ${matchCount}` : "No matches") : ""}
          </span>
          <button type="button" aria-label="Previous match" disabled={!matchCount} onClick={() => move(-1)} className="p-1 disabled:opacity-40">
            <Icon name="keyboard_arrow_up" className="text-base" />
          </button>
          <button type="button" aria-label="Next match" disabled={!matchCount} onClick={() => move(1)} className="p-1 disabled:opacity-40">
            <Icon name="keyboard_arrow_down" className="text-base" />
          </button>
          <button type="button" aria-label="Close find" onClick={close} className="p-1">
            <Icon name="close" className="text-base" />
          </button>
        </div>
      )}
    </div>
  );
}
