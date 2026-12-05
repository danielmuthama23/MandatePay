"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

export default function Header() {
  const path = usePathname();
  return (
    <header className="top">
      <Link href="/" className="brand" aria-label="MandatePay home">
        <span className="mark" aria-hidden="true" />
        <h1>MandatePay</h1>
      </Link>
      <nav className="nav" aria-label="Main">
        <Link href="/" aria-current={path === "/" ? "page" : undefined}>Invoices</Link>
        <Link href="/knowledge" aria-current={path === "/knowledge" ? "page" : undefined}>Knowledge base</Link>
      </nav>
    </header>
  );
}
