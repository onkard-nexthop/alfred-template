import { MutationCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, RouterProvider } from "react-router";
import { retryOnce } from "./api/api";
import { dismissStaleErrors } from "./lib/toast";
import { routes } from "./routes";

// Any new write clears error toasts left from the last one. A query retries once, but never after
// a 503 (a refused file), so the error state and its Retry button show at once.
export const queryClient = new QueryClient({
  mutationCache: new MutationCache({ onMutate: () => dismissStaleErrors() }),
  defaultOptions: { queries: { retry: retryOnce, refetchOnWindowFocus: false } },
});
const router = createBrowserRouter(routes);

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
