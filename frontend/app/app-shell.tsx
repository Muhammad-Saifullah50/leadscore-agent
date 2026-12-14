"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV_ITEMS = [
  { href: "/", label: "Submit lead", icon: "M12 5v14M5 12h14" },
  {
    href: "/dashboard",
    label: "Qualification runs",
    icon: "M4 6h16M4 12h16M4 18h10",
  },
];

export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <Link className="brand" href="/">
          <span className="brand-mark" aria-hidden="true">
            LS
          </span>
          <span className="brand-name">LeadScore</span>
        </Link>

        <nav aria-label="Main">
          <ul className="nav-list">
            {NAV_ITEMS.map((item) => {
              const isActive =
                item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
              return (
                <li key={item.href}>
                  <Link
                    aria-current={isActive ? "page" : undefined}
                    className={`nav-link${isActive ? " nav-link-active" : ""}`}
                    href={item.href}
                  >
                    <svg aria-hidden="true" fill="none" height="18" stroke="currentColor" strokeLinecap="round" strokeWidth="2" viewBox="0 0 24 24" width="18">
                      <path d={item.icon} />
                    </svg>
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="sidebar-footer">
          <p className="sidebar-footer-title">Public portfolio demo</p>
          <p>Use synthetic data only. Submissions are visible to every visitor.</p>
        </div>
      </aside>

      <div className="app-main">{children}</div>
    </div>
  );
}
