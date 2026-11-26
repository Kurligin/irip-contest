import { Navigate, Route, Routes } from "react-router-dom";
import { StudentLesson } from "./pages/StudentLesson";
import { StudentTask } from "./pages/StudentTask";
import { TeacherGroups } from "./pages/TeacherGroups";
import { TeacherReport } from "./pages/TeacherReport";
import { TeacherTaskEdit } from "./pages/TeacherTaskEdit";
import { TeacherTests } from "./pages/TeacherTests";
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
      <Route path="/teacher/practice/:id/task" element={<TeacherTaskEdit />} />
      <Route path="/teacher/practice/:id/tests" element={<TeacherTests />} />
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
