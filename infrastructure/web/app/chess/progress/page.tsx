import { ChessProgress } from "@/components/chess/ChessProgress";

export const metadata = { title: "Progress · Chess · Daybook" };

export default function ChessProgressPage() {
  return (
    <main className="max-w-3xl mx-auto px-4 pb-20 pt-8">
      <ChessProgress />
    </main>
  );
}
