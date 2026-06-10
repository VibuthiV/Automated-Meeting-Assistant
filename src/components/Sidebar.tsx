"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Robot,
  Layout,
  Rocket,
  Archive,
  CalendarBlank
} from "@phosphor-icons/react";

export default function Sidebar() {
  const pathname = usePathname();

  const links = [
    { href: "/", label: "Dashboard", icon: Layout },
    { href: "/extractor", label: "New Extraction", icon: Rocket },
    { href: "/reports", label: "Reports Archive", icon: Archive },
    { href: "/calendar", label: "Calendar Sync", icon: CalendarBlank },
  ];

  return (
    <aside className="w-full md:w-64 bg-[#f5f5f7] border-b md:border-b-0 md:border-r border-[#e0e0e0] md:h-screen md:sticky md:top-0 flex flex-col p-6 shrink-0 justify-between">
      <div className="flex flex-col gap-8 w-full">
        {/* Brand Header */}
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-[11px] bg-white border border-[#e0e0e0] flex items-center justify-center text-[#0066cc]">
            <Robot size={18} weight="fill" />
          </div>
          <div>
            <span className="block font-semibold text-[#1d1d1f] text-[15px] tracking-tight leading-none font-display">Meeting Bot</span>
            <span className="text-[9px] text-[#7a7a7a] tracking-wider mt-1 block uppercase font-semibold">AI Synthesizer</span>
          </div>
        </div>

        {/* Navigation Links */}
        <nav className="flex flex-row md:flex-col gap-1 w-full overflow-x-auto md:overflow-visible pb-2 md:pb-0 scrollbar-none">
          {links.map((link) => {
            const Icon = link.icon;
            const isActive = pathname === link.href;

            return (
              <Link
                key={link.href}
                href={link.href}
                className={`flex items-center gap-3 px-4 py-3 rounded-[11px] text-[13px] font-medium tracking-tight transition-all duration-150 whitespace-nowrap outline-none apple-active-scale ${
                  isActive
                    ? "bg-[#0066cc] text-white"
                    : "text-[#1d1d1f] hover:bg-[#fafafc] hover:text-[#1d1d1f]"
                }`}
              >
                <Icon size={16} weight={isActive ? "fill" : "regular"} />
                <span>{link.label}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      {/* Footer Branding */}
      <div className="hidden md:block border-t border-[#e0e0e0] pt-4">
        <span className="text-[10px] text-[#7a7a7a] font-semibold tracking-wider uppercase block">Apple Design System</span>
        <span className="text-[9px] text-[#7a7a7a] mt-1 block">Light Mode Edition</span>
      </div>
    </aside>
  );
}

