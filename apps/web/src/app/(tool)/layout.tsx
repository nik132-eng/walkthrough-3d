import type { ReactNode } from "react";
import "./tool.css";

/** Full-width pages for admin tools (the site pages keep a narrow column). */
export default function Tool({ children }: { children: ReactNode }) {
  return <div className="tool">{children}</div>;
}
