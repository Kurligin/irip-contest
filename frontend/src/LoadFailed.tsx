import { Navigate, useLocation, useParams } from "react-router-dom";
import { ApiError, errorText, isOutage } from "./api/http";
import { Layout } from "./Layout";
import type { LoadFailure } from "./useLoad";

/** Страница, которую не удалось загрузить, — одна на студента и преподавателя.
 * Студента с адреса преподавателя переводит на его страницу практики. */
export function LoadFailed({ failure }: { failure: LoadFailure }) {
  const { id = "" } = useParams();
  const { pathname } = useLocation();
  const { error, retry } = failure;
  if (
    error instanceof ApiError &&
    error.status === 403 &&
    pathname.startsWith("/teacher/")
  )
    return <Navigate to={`/practice/${id}`} replace />;
  return (
    <Layout title="Практика">
      <p className="muted">{errorText(error)}</p>
      {isOutage(error) && (
        <button type="button" className="btn secondary" onClick={retry}>
          Повторить
        </button>
      )}
    </Layout>
  );
}
