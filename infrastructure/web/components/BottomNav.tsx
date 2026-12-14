"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { CalendarDays, Target, List, Wallet, Globe, Camera, HeartPulse, TrendingUp, PlaneTakeoff, Apple, Hammer, ChessKnight } from "lucide-react";
import { ThemeToggle } from "@/components/ThemeToggle";

const tabs = [
  { href: "/",             label: "Today",    icon: CalendarDays },
  { href: "/timeline",     label: "Timeline", icon: List },
  { href: "/plan",         label: "Plan",     icon: Target },
  { href: "/moments",      label: "Moments",  icon: Camera },
  { href: "/money",        label: "Finance",  icon: Wallet },
  { href: "/omyra",        label: "Omyra · Training", icon: Hammer },
  { href: "/chess",        label: "Chess",    icon: ChessKnight },
  { href: "/health",       label: "Health",   icon: HeartPulse },
  { href: "/food",         label: "Food",     icon: Apple },
  { href: "/aviation",     label: "Logbook",  icon: PlaneTakeoff },
  { href: "/correlations", label: "Insights", icon: TrendingUp },
  { href: "/explore",      label: "Explore",  icon: Globe },
];

export function BottomNav() {
  const pathname = usePathname();

  function isActive(href: string) {
    if (href === "/") return pathname === "/" || pathname.startsWith("/day/");
    if (href === "/timeline") return pathname.startsWith("/timeline") || pathname.startsWith("/life");
    if (href === "/money") return pathname.startsWith("/money");
    if (href === "/health") return pathname.startsWith("/health");
    if (href === "/food") return pathname.startsWith("/food");
    if (href === "/aviation") return pathname.startsWith("/aviation");
    if (href === "/correlations") return pathname.startsWith("/correlations");
    if (href === "/omyra") return pathname.startsWith("/omyra") || pathname.startsWith("/race") || pathname.startsWith("/training");
    return pathname.startsWith(href);
  }

  return (
    <nav className="fixed top-0 left-0 right-0 z-50 border-b border-[#27272A] bg-[#09090B]/95 backdrop-blur-sm">
      {/* Scrolls sideways on phones (11 destinations don't fit 375px); centred on wider screens */}
      <div className="flex items-center justify-start sm:justify-center gap-1 max-w-2xl mx-auto px-2 sm:px-4 h-11 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {tabs.map(({ href, label, icon: Icon }) => {
          const active = isActive(href);
          return (
            <Link
              key={href}
              href={href}
              title={label}
              className={`shrink-0 flex items-center justify-center w-10 h-10 rounded-lg transition-colors ${
                active
                  ? "text-[#F59E0B] bg-[#F59E0B]/10"
                  : "text-[#52525B] hover:text-[#A1A1AA] hover:bg-[#18181B]"
              }`}
            >
              <Icon size={18} strokeWidth={active ? 2 : 1.5} />
            </Link>
          );
        })}
        <div className="shrink-0"><ThemeToggle /></div>
      </div>
    </nav>
  );
}
