import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  Outlet,
  Link,
  createRootRouteWithContext,
  useRouter,
  type ErrorComponentProps,
} from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { PublicPage } from "@/components/vt/Brand";

function NotFoundComponent() {
  return (
    <PublicPage>
      <p className="type-display text-[56px] leading-none">404</p>
      <h1 className="type-h1 mt-4">Page not found</h1>
      <p className="type-small mt-2 text-muted-foreground">
        The page you're looking for doesn't exist or has been moved.
      </p>
      <Button asChild className="mt-6">
        <Link to="/">Go home</Link>
      </Button>
    </PublicPage>
  );
}

function ErrorComponent({ error, reset }: ErrorComponentProps) {
  console.error(error);
  const router = useRouter();

  function tryAgain() {
    // Drop the loaded data first: a malformed response in the cache would only
    // break the page again.
    (router.options.context as { queryClient: QueryClient }).queryClient.clear();
    router.invalidate();
    reset();
  }

  return (
    <PublicPage>
      <h1 className="type-h1">This page didn't load</h1>
      <p className="type-small mt-2 text-muted-foreground">
        Something went wrong on our end. You can try refreshing or head back home.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-3">
        <Button onClick={tryAgain}>Try again</Button>
        <Button asChild variant="outline" size="default">
          <a href="/">Go home</a>
        </Button>
      </div>
    </PublicPage>
  );
}

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: RootComponent,
  notFoundComponent: NotFoundComponent,
  errorComponent: ErrorComponent,
});

function RootComponent() {
  const { queryClient } = Route.useRouteContext();

  return (
    <QueryClientProvider client={queryClient}>
      {/* Required: nested routes render here. Removing <Outlet /> breaks all child routes. */}
      <Outlet />
    </QueryClientProvider>
  );
}
