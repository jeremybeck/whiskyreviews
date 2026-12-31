import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { AppShell } from "../components/app-shell";
import {THEME_BOOT} from '../lib/device-theme';

export const metadata: Metadata = {
  title: "Drammerly",
  description: "Drammerly",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{__html:THEME_BOOT}}/></head>
      <body><AppShell>{children}</AppShell></body>
    </html>
  );
}
