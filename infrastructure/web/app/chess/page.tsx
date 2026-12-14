import { ChessHome } from "@/components/chess/ChessHome";

export const metadata = { title: "Chess · Daybook" };

export default function ChessPage() {
  return (
    <main className="max-w-3xl mx-auto px-4 pb-20 pt-8">
      <ChessHome />
    </main>
  );
}
