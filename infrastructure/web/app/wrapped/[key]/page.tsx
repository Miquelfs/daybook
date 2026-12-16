import Link from "next/link";
import { Story } from "@/components/wrapped/Story";

export const metadata = { title: "Wrapped · Daybook" };

export default async function WrappedStoryPage({ params }: { params: Promise<{ key: string }> }) {
  const { key } = await params;
  return (
    <main className="max-w-2xl mx-auto px-4 pb-20 pt-8">
      <Link href="/wrapped" className="text-xs text-[#71717A] hover:text-[#A1A1AA] uppercase tracking-widest inline-block mb-4">
        ← Wrapped
      </Link>
      <Story wkey={decodeURIComponent(key)} />
    </main>
  );
}
