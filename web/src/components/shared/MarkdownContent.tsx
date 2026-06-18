import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn, nodeText, slugify } from "@/lib/utils";

interface MarkdownContentProps {
  content: string;
  className?: string;
  components?: Components;
}

const HEADING_TAGS = ["h1", "h2", "h3", "h4"] as const;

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

export function MarkdownContent({ content, className, components }: MarkdownContentProps) {
  return (
    <div
      className={cn(
        "prose prose-tokenized max-w-none font-body",
        "[&_p]:my-2 [&_p]:leading-relaxed [&_h1]:font-display [&_h1]:text-display [&_h2]:font-display [&_h2]:text-headline-md [&_h3]:font-display [&_h3]:text-title [&_ul]:my-2",
        "[&_code]:rounded [&_code]:bg-surface-container [&_code]:px-1 [&_code]:font-label [&_code]:text-caption",
        "[&_pre]:rounded-xl [&_pre]:border [&_pre]:border-outline-variant [&_pre]:bg-surface-container-highest [&_pre]:p-4",
        className,
      )}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{ ...buildHeadingComponents(), ...components }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
