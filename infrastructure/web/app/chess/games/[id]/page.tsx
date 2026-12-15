import { GameReview } from "@/components/chess/GameReview";

export const metadata = { title: "Game · Chess · Daybook" };

export default async function GamePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <main className="max-w-5xl mx-auto px-4 pb-20 pt-8">
      <GameReview id={id} />
    </main>
  );
}
