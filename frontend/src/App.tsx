import { Navigate, Route, Routes } from "react-router-dom";
import { StudentLesson } from "./pages/StudentLesson";
import { StudentTask } from "./pages/StudentTask";
import { TeacherGroups } from "./pages/TeacherGroups";
import { TeacherReport } from "./pages/TeacherReport";
import { TeacherTasks } from "./pages/TeacherTasks";
import { TeacherWork, WorkRedirect } from "./pages/TeacherWork";

export function App() {
  return (
    <Routes>
      <Route path="/practice/:id" element={<StudentLesson />} />
      <Route path="/practice/:id/task/:n" element={<StudentTask />} />
      <Route
        path="/teacher/practice/:id"
        element={<Navigate to="report" replace />}
      />
      <Route
        path="/teacher/practice/:id/tasks/:sub?"
        element={<TeacherTasks />}
      />
      {/* старые адреса вкладок «Задание» и «Тесты» */}
      <Route
        path="/teacher/practice/:id/task"
        element={<Navigate to="../tasks" relative="path" replace />}
      />
      <Route
        path="/teacher/practice/:id/tests"
        element={<Navigate to="../tasks/tests" relative="path" replace />}
      />
      <Route path="/teacher/practice/:id/groups" element={<TeacherGroups />} />
      <Route path="/teacher/practice/:id/report" element={<TeacherReport />} />
      <Route
        path="/teacher/practice/:id/student/:uid/task/:n"
        element={<TeacherWork />}
      />
      <Route
        path="/teacher/practice/:id/work/:sid"
        element={<WorkRedirect />}
      />
    </Routes>
  );
}
