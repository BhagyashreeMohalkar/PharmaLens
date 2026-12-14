import { CheckCircle2, Clock, FileText, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";

export function StatusBadge({ status }: { status: string }) {
  switch (status) {
    case "indexed":
      return (
        <Badge tone="emerald">
          <CheckCircle2 className="h-3 w-3" />
          Ready
        </Badge>
      );
    case "extracted":
      return (
        <Badge tone="blue">
          <FileText className="h-3 w-3" />
          Text Read
        </Badge>
      );
    case "processing":
    case "pending":
      return (
        <Badge tone="amber">
          <Clock className="h-3 w-3" />
          Processing
        </Badge>
      );
    case "failed":
      return (
        <Badge tone="red">
          <XCircle className="h-3 w-3" />
          Could Not Read
        </Badge>
      );
    default:
      return <Badge tone="neutral">{status}</Badge>;
  }
}
