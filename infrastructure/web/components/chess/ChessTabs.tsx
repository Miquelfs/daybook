import { ChartLine, ChessKnight, Puzzle } from "lucide-react";
import { SectionTabs } from "@/components/ui/kit";

const TABS = [
  { href: "/chess", label: "Today", icon: ChessKnight },
  { href: "/chess/progress", label: "Progress", icon: ChartLine },
  { href: "/chess/puzzles", label: "Puzzles", icon: Puzzle },
] as const;

export function ChessTabs({ active }: { active: "/chess" | "/chess/progress" | "/chess/puzzles" }) {
  return <SectionTabs tabs={TABS} active={active} />;
}
