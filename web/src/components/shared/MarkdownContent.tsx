import { useState } from "react";
import type { Root, RootContent } from "mdast";
import type { Components } from "react-markdown";
import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import { isExternalUrl, isTauriRuntime, openExternalUrl } from "@/lib/external-navigation";
import { cn, nodeText, slugify } from "@/lib/utils";

interface MarkdownContentProps {
  content: string;
  className?: string;
  components?: Components;
  headingScale?: "reader" | "compact";
}

const HEADING_TAGS = ["h1", "h2", "h3", "h4"] as const;

/** GFM keeps Markdown escapes in bare URLs, unlike explicit Markdown links.
 * Repair only those autolinks after parsing, never source text or code nodes.
 */
function remarkReadableAutolinks() {
  return (tree: Root, file: { value: unknown }) => {
    const source = String(file.value);
    function walk(node: Root | RootContent) {
      if (node.type === "link" && node.children.length === 1) {
        const label = node.children[0];
        const raw = source.slice(node.position?.start.offset, node.position?.end.offset);
        if (label.type === "text" && /^https?:\/\//i.test(raw)
          && raw === node.url && label.value === raw) {
          // CommonMark backslash escapes cover ASCII punctuation only. Keep
          // percent-encoded bytes intact, including literal encoded backslashes.
          node.url = raw.replace(/\\([!-/:-@[-`{-~])/g, "$1");
          label.value = node.url;
        }
      }
      if ("children" in node) node.children.forEach(walk);
    }
    walk(tree);
  };
}

function safeMarkdownUrl(url: string): string {
  const safe = defaultUrlTransform(url);
  // Protocol-relative web links also need the desktop external opener.
  if (safe.startsWith("//")) return `https:${safe}`;
  if (/^[a-z][a-z\d+.-]*:/i.test(safe) && !isExternalUrl(safe)) return "";
  return safe;
}

const MarkdownLink: Components["a"] = ({ node: _node, href, children, ...props }) => {
  const [failed, setFailed] = useState(false);
  if (!href) return <span>{children}</span>;
  const external = isExternalUrl(href);

  return (
    <>
      <a
        {...props}
        href={href}
        target={external ? "_blank" : undefined}
        rel={external ? "noopener noreferrer" : undefined}
        onClick={(event) => {
          if (!external || !isTauriRuntime()) return;
          event.preventDefault();
          setFailed(false);
          void openExternalUrl(href).catch(() => setFailed(true));
        }}
        onAuxClick={(event) => {
          if (event.button !== 1 || !external || !isTauriRuntime()) return;
          event.preventDefault();
          setFailed(false);
          void openExternalUrl(href).catch(() => setFailed(true));
        }}
      >
        {children}
      </a>
      {failed && <span role="status"> Could not open link. Try again.</span>}
    </>
  );
};

/**
 * Default heading components that stamp a slugified `id` on every heading so
 * citation jumps can resolve a section anchor via `document.getElementById`.
 * User-supplied components override these per tag.
 */
function buildHeadingComponents(): Components {
  const headingComponents: Components = {};
  for (const tag of HEADING_TAGS) {
    headingComponents[tag] = ({ node: _node, children, ...props }) => {
      const id = slugify(nodeText(children));
      const Tag = tag;
      return (
        <Tag id={id} {...props}>
          {children}
        </Tag>
      );
    };
  }
  return headingComponents;
}

export function MarkdownContent({ content, className, components, headingScale = "reader" }: MarkdownContentProps) {
  return (
    <div
      className={cn(
        "markdown-content prose prose-tokenized max-w-none font-body",
        "[&_p]:my-2 [&_p]:leading-relaxed [&_h1]:font-display [&_h2]:font-display [&_h3]:font-display [&_ul]:my-2",
        headingScale === "compact"
          ? "[&_h1]:text-xl [&_h1]:leading-snug [&_h2]:text-lg [&_h2]:leading-snug [&_h3]:text-base [&_h4]:text-base [&_h5]:text-base [&_h6]:text-base"
          : "[&_h1]:text-display [&_h2]:text-headline-md [&_h3]:text-title",
        "[&_code]:rounded [&_code]:bg-surface-container [&_code]:px-1 [&_code]:font-label [&_code]:text-caption",
        "[&_pre]:rounded-xl [&_pre]:border [&_pre]:border-outline-variant [&_pre]:bg-surface-container-highest [&_pre]:p-4",
        className,
      )}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkReadableAutolinks]}
        urlTransform={safeMarkdownUrl}
        components={{ ...buildHeadingComponents(), a: MarkdownLink, ...components }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
