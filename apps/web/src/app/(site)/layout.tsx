import type { ReactNode } from "react";
import "./site.css";

export default function Site({ children }: { children: ReactNode }) {
  return <main>{children}</main>;
}
