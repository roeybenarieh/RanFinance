import { useEffect, useRef, useState } from "react";

interface LoadState<T> {
  data?: T;
  error?: unknown;
  loading: boolean;
}

export function useLoad<T>(load: () => Promise<T>, key: string) {
  const [state, setState] = useState<LoadState<T>>({ loading: true });
  const [refresh, setRefresh] = useState(0);
  const loader = useRef(load);
  loader.current = load;

  useEffect(() => {
    let ignore = false;
    setState((previous) => ({ data: previous.data, loading: true }));
    loader
      .current()
      .then((data) => {
        if (!ignore) setState({ data, loading: false });
      })
      .catch((error: unknown) => {
        if (!ignore) setState({ error, loading: false });
      });
    return () => {
      ignore = true;
    };
  }, [key, refresh]);

  return { ...state, reload: () => setRefresh((value) => value + 1) };
}
