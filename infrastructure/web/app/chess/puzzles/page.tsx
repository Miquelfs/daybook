import { PuzzleTrainer } from "@/components/chess/PuzzleTrainer";

export const metadata = { title: "Puzzles · Chess · Daybook" };

export default function PuzzlesPage() {
  return (
    <main className="max-w-5xl mx-auto px-4 pb-20 pt-8">
      <PuzzleTrainer />
    </main>
  );
}
