import AuthForm from "@/components/AuthForm";

// The ?next= value is read here on the server and passed in, so the form is
// rendered complete in one go. Reading it in the browser (useSearchParams)
// made Next.js show a placeholder first and swap the real form in, which on
// slow machines threw away whatever had already been typed.
export default async function Page({ searchParams }: { searchParams: Promise<{ next?: string }> }) {
  const { next } = await searchParams;
  return <AuthForm mode="signup" next={next ?? null} />;
}
