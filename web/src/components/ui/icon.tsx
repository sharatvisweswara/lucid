import { cn } from "@/lib/utils";

interface IconProps {
  name: string;
  fill?: boolean;
  className?: string;
}

export function Icon({ name, fill = false, className }: IconProps) {
  return (
    <span
      className={cn("material-symbols-outlined", className)}
      style={fill ? { fontVariationSettings: "'FILL' 1, 'wght' 400, 'GRAD' 0, 'opsz' 20" } : undefined}
      aria-hidden
    >
      {name}
    </span>
  );
}
