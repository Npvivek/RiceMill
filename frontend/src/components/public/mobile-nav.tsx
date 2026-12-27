"use client";

import Link from "next/link";
import { useState } from "react";
import { Menu, Wheat } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent } from "@/components/ui/sheet";

export function MobilePublicNav() {
  const [open, setOpen] = useState(false);

  return (
    <div className="sm:hidden">
      <Button
        type="button"
        variant="ghost"
        size="icon"
        aria-label="Open navigation menu"
        onClick={() => setOpen(true)}
      >
        <Menu className="h-5 w-5" />
      </Button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="right" className="w-64 p-0">
          <div className="flex h-full flex-col">
            <div className="flex items-center gap-2.5 border-b border-border px-4 py-4">
              <Wheat className="h-5 w-5 text-amber-700 dark:text-amber-300" />
              <div>
                <p className="text-sm font-bold text-amber-900 dark:text-amber-200">Panduranga Rice Mill</p>
                <p className="text-xs text-muted-foreground">Hanuman Junction, Eluru</p>
              </div>
            </div>
            <nav className="flex flex-col gap-1 p-3" aria-label="Mobile navigation">
              <Link
                href="/products"
                onClick={() => setOpen(false)}
                className="rounded-lg px-3 py-2.5 text-sm font-medium hover:bg-amber-50 hover:text-amber-900 dark:hover:bg-amber-900/20 dark:hover:text-amber-200"
              >
                Products &amp; Availability
              </Link>
              <Link
                href="/contact"
                onClick={() => setOpen(false)}
                className="rounded-lg px-3 py-2.5 text-sm font-medium hover:bg-amber-50 hover:text-amber-900 dark:hover:bg-amber-900/20 dark:hover:text-amber-200"
              >
                Contact Us
              </Link>
              <Link
                href="/dashboard"
                onClick={() => setOpen(false)}
                className="rounded-lg px-3 py-2.5 text-sm font-medium text-amber-800 hover:bg-amber-50 dark:text-amber-300 dark:hover:bg-amber-900/20"
              >
                Mill Dashboard
              </Link>
            </nav>
          </div>
        </SheetContent>
      </Sheet>
    </div>
  );
}
