import { DocumentRow } from "@/components/shared/DocumentRow";
import type { InboxItem } from "@/data/types";

interface InboxRowProps {
  item: InboxItem;
  selected: boolean;
  onClick: () => void;
  showClassifier?: boolean;
}

export function InboxRow({ item, selected, onClick, showClassifier }: InboxRowProps) {
  return (
    <DocumentRow
      document={item.document}
      selected={selected}
      onClick={onClick}
      triage_labels={item.triage_labels}
      archived_at={item.archived_at}
      snippet={item.snippet}
      classifier_score={item.classifier_score}
      showClassifier={showClassifier}
    />
  );
}
