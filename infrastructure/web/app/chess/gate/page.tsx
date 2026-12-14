import { GateView } from "@/components/chess/GateView";

export const metadata = { title: "Before you play · Daybook" };

export default function ChessGatePage() {
  return (
    <main className="max-w-xl mx-auto px-4 pb-20 pt-8">
      <GateView />
    </main>
  );
}
