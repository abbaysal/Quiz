"use client";
// A student's code (and name, when names are shown) that opens their sheet.
import Link from "next/link";
import { useSelection } from "./Selection";

export default function StudentLink({ code }: { code: string }) {
  const { label } = useSelection();
  return (
    <Link
      href={`/students?code=${encodeURIComponent(code)}`}
      className="text-ink underline decoration-line underline-offset-2 hover:decoration-accent hover:text-accent"
      title="Ouvrir la fiche de l'élève"
    >
      {label(code)}
    </Link>
  );
}
