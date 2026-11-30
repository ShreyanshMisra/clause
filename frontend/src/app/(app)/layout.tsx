import { AppNav } from "@/components/AppNav";

// Shared shell for the app pages. Upload works as a guest, so there is no blanket
// auth guard here; pages that need an account (the dashboard) check for themselves.
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <AppNav />
      {children}
    </>
  );
}
