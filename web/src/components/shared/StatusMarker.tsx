import { Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { DocumentStatus } from "@/data/types";

export function StatusMarker({ status }: { status: DocumentStatus }) {
  if (status === "ready") return null;

  if (status === "processing") {
    return (
      <Badge variant="processing" className="gap-1">
        <Loader2 className="h-3 w-3 animate-spin motion-reduce:animate-none" aria-hidden />
        Processing
      </Badge>
    );
  }

  if (status === "failed") {
    return <Badge variant="failed">Failed</Badge>;
  }

  return <Badge variant="default">Queued</Badge>;
}
