import type { ReactNode } from "react";

// same inline icon as the standalone viewer, so browsers do not ask for /favicon.ico
const ICON = "data:image/svg+xml," + encodeURIComponent("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><rect width='32' height='32' rx='7' fill='#b9603a'/><path d='M7 17l9-8 9 8v8H7z' fill='#f1eadf'/></svg>");
export const metadata = { title: "Home Walkthrough", icons: { icon: ICON } };

export default function Root({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
      </head>
      <body>{children}</body>
    </html>
  );
}
