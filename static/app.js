const state = {
  view: "dashboard",
  courses: [],
  students: [],
  fees: [],
  attendanceSheet: [],
  attendanceReport: [],
};

// --- Helpers ---
function esc(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function money(val) {
  const num = Number(val || 0);
  return "₹" + num.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function todayISO() {
  return new Date().toISOString().slice(0, 10);
}

function statusBadge(status) {
  const map = {
    Active: "success",
    Paid: "success",
    Present: "success",
    Partial: "warning",
    Pending: "warning",
    Late: "warning",
    Overdue: "danger",
    Absent: "danger",
    Inactive: "muted",
    Graduated: "info",
    Excused: "info",
    Unmarked: "muted",
  };
  return `<span class="badge badge-${map[status] || "muted"}">${esc(status)}</span>`;
}

async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && !url.startsWith("/api/auth/")) {
    showLogin();
    throw new Error("Session expired. Please sign in again.");
  }
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

function showLogin() {
  document.getElementById("loginOverlay").style.display = "flex";
  document.getElementById("appShell").style.display = "none";
}

function showApp() {
  document.getElementById("loginOverlay").style.display = "none";
  document.getElementById("appShell").style.display = "flex";
}

function toast(msg, isError = false) {
  const box = document.getElementById("toastContainer");
  const el = document.createElement("div");
  el.className = `toast${isError ? " error" : ""}`;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

function openModal(title, html) {
  document.getElementById("modalTitle").textContent = title;
  document.getElementById("modalBody").innerHTML = html;
  document.getElementById("modalBackdrop").classList.add("open");
}

function closeModal() {
  document.getElementById("modalBackdrop").classList.remove("open");
}

function downloadCSV(filename, headers, rows) {
  const csvCell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines = [headers.map(csvCell).join(",")];
  rows.forEach((r) => lines.push(r.map(csvCell).join(",")));
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}

// --- Navigation ---
const VIEW_TITLES = {
  dashboard: "Dashboard",
  students: "Students Directory",
  courses: "Courses & Fee Structure",
  fees: "Fees & Payments",
  attendance: "Attendance Tracker",
};

async function switchView(view) {
  state.view = view;
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === view);
  });
  document.querySelectorAll(".view").forEach((v) => {
    v.classList.toggle("active", v.id === `view-${view}`);
  });
  document.getElementById("pageTitle").textContent = VIEW_TITLES[view] || "AcademyHub";
  document.getElementById("sidebar").classList.remove("open");

  if (view === "dashboard") await loadDashboard();
  if (view === "students") await loadStudents();
  if (view === "courses") await loadCourses();
  if (view === "fees") await loadFees();
  if (view === "attendance") await loadAttendanceView();
}

// --- Courses ---
async function loadCourses() {
  state.courses = await api("/api/courses");
  populateCourseSelects();
  renderCourses();
}

function populateCourseSelects() {
  const selects = [
    ["studentCourseFilter", "All Courses"],
    ["feeCourseFilter", "All Courses"],
    ["attReportCourseFilter", "All Courses"],
    ["attCourseSelect", "All Classes / Students", "all"],
  ];
  selects.forEach(([id, emptyLabel, emptyVal = ""]) => {
    const el = document.getElementById(id);
    if (!el) return;
    const prev = el.value;
    const opts = emptyLabel ? `<option value="${emptyVal}">${emptyLabel}</option>` : "";
    el.innerHTML =
      opts +
      state.courses
        .map((c) => `<option value="${c.id}">${esc(c.name)} (${esc(c.code)})</option>`)
        .join("");
    if (prev && [...el.options].some((o) => o.value === prev)) {
      el.value = prev;
    }
  });
}

function renderCourses() {
  const grid = document.getElementById("coursesGrid");
  if (!state.courses.length) {
    grid.innerHTML = `<div class="card muted">No courses yet. Click "+ Add Course" to create one.</div>`;
    return;
  }
  grid.innerHTML = state.courses
    .map((c) => {
      const totalInitial = Number(c.tuition_fee) + Number(c.admission_fee) + Number(c.material_fee);
      return `
      <div class="course-card">
        <div class="card-header" style="margin-bottom:0">
          <div>
            <span class="course-code">${esc(c.code)}</span>
            <h3 style="margin-top:6px;font-size:16px">${esc(c.name)}</h3>
          </div>
          <span class="badge badge-info">${c.enrolled_count} students</span>
        </div>
        <div class="muted">
          <div><strong>Instructor:</strong> ${esc(c.instructor || "TBA")}</div>
          <div><strong>Schedule:</strong> ${esc(c.schedule || "Flexible")}</div>
          <div><strong>Cycle:</strong> ${esc(c.billing_cycle)}</div>
        </div>
        <div class="fee-breakdown">
          <div>Tuition: <strong>${money(c.tuition_fee)}</strong></div>
          <div>Admission: <strong>${money(c.admission_fee)}</strong></div>
          <div>Materials: <strong>${money(c.material_fee)}</strong></div>
          <div>1st Term: <strong>${money(totalInitial)}</strong></div>
        </div>
        <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:auto">
          <button class="btn btn-secondary btn-sm" onclick="openCourseModal(${c.id})">Edit</button>
          <button class="btn btn-danger btn-sm" onclick="deleteCourse(${c.id})">Delete</button>
        </div>
      </div>`;
    })
    .join("");
}

function openCourseModal(courseId = null) {
  const c = courseId ? state.courses.find((x) => x.id === courseId) : {};
  openModal(
    courseId ? "Edit Course & Fee Structure" : "Add Course & Fee Structure",
    `<form id="courseForm">
      <div class="form-grid">
        <div class="form-group">
          <label>Course Name *</label>
          <input class="input" name="name" required value="${esc(c?.name || "")}" placeholder="e.g. Python Bootcamp" />
        </div>
        <div class="form-group">
          <label>Course Code *</label>
          <input class="input" name="code" required value="${esc(c?.code || "")}" placeholder="e.g. PY-101" />
        </div>
        <div class="form-group">
          <label>Instructor</label>
          <input class="input" name="instructor" value="${esc(c?.instructor || "")}" />
        </div>
        <div class="form-group">
          <label>Schedule</label>
          <input class="input" name="schedule" value="${esc(c?.schedule || "")}" placeholder="Mon/Wed 5:00 PM" />
        </div>
        <div class="form-group">
          <label>Tuition Fee (₹)</label>
          <input class="input" type="number" step="0.01" min="0" name="tuition_fee" value="${c?.tuition_fee ?? 0}" />
        </div>
        <div class="form-group">
          <label>Admission Fee (₹)</label>
          <input class="input" type="number" step="0.01" min="0" name="admission_fee" value="${c?.admission_fee ?? 0}" />
        </div>
        <div class="form-group">
          <label>Material / Lab Fee (₹)</label>
          <input class="input" type="number" step="0.01" min="0" name="material_fee" value="${c?.material_fee ?? 0}" />
        </div>
        <div class="form-group">
          <label>Billing Cycle</label>
          <select class="input" name="billing_cycle">
            ${["Monthly", "Quarterly", "Semester", "One-Time"]
              .map((b) => `<option value="${b}" ${c?.billing_cycle === b ? "selected" : ""}>${b}</option>`)
              .join("")}
          </select>
        </div>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">${courseId ? "Save Changes" : "Create Course"}</button>
      </div>
    </form>`
  );

  document.getElementById("courseForm").onsubmit = async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target).entries());
    try {
      if (courseId) {
        await api(`/api/courses/${courseId}`, { method: "PUT", body: JSON.stringify(body) });
        toast("Course updated");
      } else {
        await api("/api/courses", { method: "POST", body: JSON.stringify(body) });
        toast("Course created");
      }
      closeModal();
      await loadCourses();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

async function deleteCourse(id) {
  if (!confirm("Delete this course? Enrolled students will remain but become unassigned.")) return;
  try {
    await api(`/api/courses/${id}`, { method: "DELETE" });
    toast("Course deleted");
    await loadCourses();
  } catch (err) {
    toast(err.message, true);
  }
}

// --- Dashboard ---
async function loadDashboard() {
  const data = await api("/api/dashboard");
  const kpis = [
    { label: "Total Students", value: data.total_students, sub: `${data.active_students} currently active` },
    { label: "Active Courses", value: data.total_courses, sub: "Batches & fee plans" },
    { label: "Fees Collected", value: money(data.total_collected), sub: `${money(data.total_pending)} pending dues` },
    {
      label: "Attendance Rate",
      value: `${data.attendance_rate}%`,
      sub: data.attendance_marked ? `${data.attendance_marked} marked on ${data.attendance_date}` : "No records yet",
    },
  ];
  document.getElementById("dashboardKpis").innerHTML = kpis
    .map(
      (k) => `
      <div class="kpi-card">
        <div class="kpi-label">${esc(k.label)}</div>
        <div class="kpi-value">${esc(k.value)}</div>
        <div class="kpi-sub">${esc(k.sub)}</div>
      </div>`
    )
    .join("");

  const overdueBody = document.getElementById("dashOverdueBody");
  overdueBody.innerHTML = data.overdue_fees.length
    ? data.overdue_fees
        .map(
          (f) => `
        <tr>
          <td><strong>${esc(f.student_name)}</strong><div class="muted">${esc(f.roll_no)}</div></td>
          <td>${esc(f.title)}</td>
          <td>${esc(f.due_date)}</td>
          <td><strong>${money(f.amount - f.paid_amount)}</strong></td>
          <td>${statusBadge(f.status)}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="5" class="muted">No pending or overdue fees!</td></tr>`;

  const payBody = document.getElementById("dashPaymentsBody");
  payBody.innerHTML = data.recent_payments.length
    ? data.recent_payments
        .map(
          (p) => `
        <tr>
          <td><strong>${esc(p.student_name)}</strong><div class="muted">${esc(p.roll_no)}</div></td>
          <td>${esc(p.title)}</td>
          <td><strong>${money(p.paid_amount)}</strong></td>
          <td>${esc(p.payment_method || "—")}</td>
          <td>${esc(p.paid_date || "—")}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="5" class="muted">No payments recorded yet.</td></tr>`;

  document.getElementById("dashCoursesGrid").innerHTML = data.course_breakdown
    .map(
      (c) => `
      <div class="course-card">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <span class="course-code">${esc(c.code)}</span>
          <span class="badge badge-info">${c.student_count} active</span>
        </div>
        <strong>${esc(c.name)}</strong>
        <div class="muted">Tuition: ${money(c.tuition_fee)} / ${esc(c.billing_cycle)}</div>
      </div>`
    )
    .join("");
}

// --- Students ---
async function loadStudents() {
  const q = document.getElementById("studentSearch").value;
  const courseId = document.getElementById("studentCourseFilter").value;
  const status = document.getElementById("studentStatusFilter").value;
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (courseId) params.set("course_id", courseId);
  if (status) params.set("status", status);

  state.students = await api(`/api/students?${params.toString()}`);
  const tbody = document.getElementById("studentsTableBody");
  if (!state.students.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="muted">No matching students found.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.students
    .map(
      (s) => `
      <tr>
        <td><strong>${esc(s.roll_no)}</strong></td>
        <td>
          <strong>${esc(s.full_name)}</strong>
          <div class="muted">${esc(s.email || "No email")}</div>
        </td>
        <td>${esc(s.course_name || "Unassigned")}</td>
        <td>
          <div>${esc(s.phone || "—")}</div>
          <div class="muted">Guardian: ${esc(s.guardian_name || "—")}</div>
        </td>
        <td><strong>${s.attendance_pct}%</strong></td>
        <td>${s.pending_fees > 0 ? `<strong style="color:var(--danger)">${money(s.pending_fees)}</strong>` : `<span class="muted">₹0.00</span>`}</td>
        <td>${statusBadge(s.status)}</td>
        <td>
          <div style="display:flex;gap:6px">
            <button class="btn btn-secondary btn-sm" onclick="openStudentModal(${s.id})">Edit</button>
            <button class="btn btn-danger btn-sm" onclick="deleteStudent(${s.id})">Delete</button>
          </div>
        </td>
      </tr>`
    )
    .join("");
}

function openStudentModal(studentId = null) {
  const s = studentId ? state.students.find((x) => x.id === studentId) : {};
  const courseOpts =
    `<option value="">-- Unassigned --</option>` +
    state.courses
      .map((c) => `<option value="${c.id}" ${s?.course_id === c.id ? "selected" : ""}>${esc(c.name)} (${esc(c.code)})</option>`)
      .join("");

  openModal(
    studentId ? "Edit Student" : "Add New Student",
    `<form id="studentForm">
      <div class="form-grid">
        <div class="form-group">
          <label>Full Name *</label>
          <input class="input" name="full_name" required value="${esc(s?.full_name || "")}" />
        </div>
        <div class="form-group">
          <label>Roll No (auto if blank)</label>
          <input class="input" name="roll_no" ${studentId ? "required" : ""} value="${esc(s?.roll_no || "")}" placeholder="e.g. ACA-006" />
        </div>
        <div class="form-group">
          <label>Class / Course</label>
          <select class="input" name="course_id" id="studentCourseSelect">${courseOpts}</select>
        </div>
        <div class="form-group">
          <label>Or Add Class / Course Manually</label>
          <input class="input" name="custom_course_name" id="customCourseInput" placeholder="e.g. Class 10 - Science" />
        </div>
        <div class="form-group">
          <label>Status</label>
          <select class="input" name="status">
            ${["Active", "Inactive", "Graduated"]
              .map((st) => `<option value="${st}" ${(s?.status || "Active") === st ? "selected" : ""}>${st}</option>`)
              .join("")}
          </select>
        </div>
        <div class="form-group">
          <label>Email</label>
          <input class="input" type="email" name="email" value="${esc(s?.email || "")}" />
        </div>
        <div class="form-group">
          <label>Phone</label>
          <input class="input" name="phone" value="${esc(s?.phone || "")}" />
        </div>
        <div class="form-group">
          <label>Guardian Name</label>
          <input class="input" name="guardian_name" value="${esc(s?.guardian_name || "")}" />
        </div>
        <div class="form-group">
          <label>Guardian Phone</label>
          <input class="input" name="guardian_phone" value="${esc(s?.guardian_phone || "")}" />
        </div>
        <div class="form-group">
          <label>Join Date</label>
          <input class="input" type="date" name="join_date" value="${esc(s?.join_date || todayISO())}" />
        </div>
        ${!studentId ? `
        <div class="form-group">
          <label>Initial Fee (₹) (auto from course if 0)</label>
          <input class="input" type="number" step="0.01" min="0" name="initial_fee" placeholder="e.g. 1500" />
        </div>` : ""}
        <div class="form-group full">
          <label>Notes</label>
          <textarea class="input" name="notes" rows="2">${esc(s?.notes || "")}</textarea>
        </div>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">${studentId ? "Save Changes" : "Add Student"}</button>
      </div>
    </form>`
  );

  document.getElementById("studentForm").onsubmit = async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target).entries());
    try {
      if (studentId) {
        await api(`/api/students/${studentId}`, { method: "PUT", body: JSON.stringify(body) });
        toast("Student updated");
      } else {
        await api("/api/students", { method: "POST", body: JSON.stringify(body) });
        toast("Student added");
      }
      closeModal();
      await loadCourses();
      await loadStudents();
      if (state.view === "dashboard") await loadDashboard();
      if (state.view === "fees") await loadFees();
      if (state.view === "attendance") await loadAttendanceView();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

async function deleteStudent(id) {
  if (!confirm("Delete this student and all their fee & attendance records?")) return;
  try {
    await api(`/api/students/${id}`, { method: "DELETE" });
    toast("Student deleted");
    await loadStudents();
  } catch (err) {
    toast(err.message, true);
  }
}

// --- Fees & Payments ---
async function loadFees() {
  const q = document.getElementById("feeSearch").value;
  const status = document.getElementById("feeStatusFilter").value;
  const courseId = document.getElementById("feeCourseFilter").value;
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (status) params.set("status", status);
  if (courseId) params.set("course_id", courseId);

  state.fees = await api(`/api/fees?${params.toString()}`);
  const tbody = document.getElementById("feesTableBody");
  if (!state.fees.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="muted">No fee records found.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.fees
    .map((f) => {
      const bal = Math.max(0, Number(f.amount) - Number(f.paid_amount));
      return `
      <tr>
        <td><strong>${esc(f.student_name)}</strong><div class="muted">${esc(f.roll_no)}</div></td>
        <td>${esc(f.course_name || "—")}</td>
        <td>${esc(f.title)}</td>
        <td>${esc(f.due_date)}</td>
        <td>${money(f.amount)}</td>
        <td>${money(f.paid_amount)}</td>
        <td><strong>${money(bal)}</strong></td>
        <td>${statusBadge(f.status)}</td>
        <td>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            ${bal > 0 ? `<button class="btn btn-primary btn-sm" onclick="openPayModal(${f.id})">+ Pay</button>` : ""}
            <button class="btn btn-secondary btn-sm" onclick="openEditFeeModal(${f.id})">Edit</button>
            <button class="btn btn-secondary btn-sm" onclick="openFeeSlipModal(${f.id})">Slip / PDF</button>
            <button class="btn btn-danger btn-sm" onclick="deleteFee(${f.id})">✕</button>
          </div>
        </td>
      </tr>`;
    })
    .join("");
}

async function openNewFeeModal() {
  state.students = await api("/api/students");
  const studentOpts = state.students
    .map((s) => `<option value="${s.id}">${esc(s.roll_no)} — ${esc(s.full_name)}</option>`)
    .join("");

  openModal(
    "Create Fee Record",
    `<form id="newFeeForm">
      <div class="form-grid">
        <div class="form-group full">
          <label>Student *</label>
          <select class="input" name="student_id" required>${studentOpts}</select>
        </div>
        <div class="form-group full">
          <label>Fee Title *</label>
          <input class="input" name="title" required placeholder="e.g. January Tuition" />
        </div>
        <div class="form-group">
          <label>Amount (₹) *</label>
          <input class="input" type="number" step="0.01" min="1" name="amount" required />
        </div>
        <div class="form-group">
          <label>Due Date *</label>
          <input class="input" type="date" name="due_date" required value="${todayISO()}" />
        </div>
        <div class="form-group">
          <label>Initial Paid Amount (₹)</label>
          <input class="input" type="number" step="0.01" min="0" name="paid_amount" value="0" />
        </div>
        <div class="form-group">
          <label>Payment Method</label>
          <select class="input" name="payment_method">
            <option value="">-- None --</option>
            <option value="Cash">Cash</option>
            <option value="Card">Card</option>
            <option value="Bank Transfer">Bank Transfer</option>
            <option value="UPI / Online">UPI / Online</option>
          </select>
        </div>
        <div class="form-group full">
          <label>Notes</label>
          <input class="input" name="notes" />
        </div>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Create Fee</button>
      </div>
    </form>`
  );

  document.getElementById("newFeeForm").onsubmit = async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target).entries());
    try {
      await api("/api/fees", { method: "POST", body: JSON.stringify(body) });
      toast("Fee record created");
      closeModal();
      await loadFees();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

function openGenerateFeesModal() {
  const courseOpts = state.courses
    .map((c) => `<option value="${c.id}">${esc(c.name)} (Tuition: ${money(c.tuition_fee)})</option>`)
    .join("");
  openModal(
    "Generate Monthly Fees for Course",
    `<form id="genFeesForm">
      <p class="muted" style="margin-bottom:14px">Creates pending fee invoices for all <strong>Active</strong> students in the selected course using its fee structure.</p>
      <div class="form-grid">
        <div class="form-group full">
          <label>Course *</label>
          <select class="input" name="course_id" required>${courseOpts}</select>
        </div>
        <div class="form-group">
          <label>Invoice Title *</label>
          <input class="input" name="title" required placeholder="e.g. January 2027 Tuition" />
        </div>
        <div class="form-group">
          <label>Due Date *</label>
          <input class="input" type="date" name="due_date" required value="${todayISO()}" />
        </div>
        <div class="form-group full">
          <label style="display:flex;align-items:center;gap:8px;cursor:pointer">
            <input type="checkbox" name="include_material" /> Include course Material/Lab fee
          </label>
        </div>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Generate Invoices</button>
      </div>
    </form>`
  );

  document.getElementById("genFeesForm").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const body = {
      course_id: fd.get("course_id"),
      title: fd.get("title"),
      due_date: fd.get("due_date"),
      include_material: fd.get("include_material") === "on",
    };
    try {
      const res = await api("/api/fees/generate", { method: "POST", body: JSON.stringify(body) });
      toast(`Generated ${res.created} fee invoices (${money(res.amount_per_student)} each)`);
      closeModal();
      await loadFees();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

function openPayModal(feeId) {
  const f = state.fees.find((x) => x.id === feeId);
  if (!f) return;
  const remaining = Math.max(0, Number(f.amount) - Number(f.paid_amount));
  openModal(
    `Add Payment — ${f.student_name}`,
    `<form id="payFeeForm">
      <div class="fee-breakdown" style="margin-bottom:14px">
        <div>Fee Item: <strong>${esc(f.title)}</strong></div>
        <div>Total Fee: <strong>${money(f.amount)}</strong></div>
        <div>Already Paid: <strong>${money(f.paid_amount)}</strong></div>
        <div>Remaining: <strong style="color:var(--danger)">${money(remaining)}</strong></div>
      </div>
      <div class="form-grid">
        <div class="form-group">
          <label>New Payment Amount (₹) *</label>
          <input class="input" type="number" step="0.01" min="0.01" max="${remaining}" name="amount" value="${remaining}" required />
        </div>
        <div class="form-group">
          <label>Payment Date *</label>
          <input class="input" type="date" name="payment_date" value="${todayISO()}" required />
        </div>
        <div class="form-group full">
          <label>Payment Method</label>
          <select class="input" name="payment_method">
            <option value="Cash">Cash</option>
            <option value="UPI / Online">UPI / Online</option>
            <option value="Bank Transfer">Bank Transfer</option>
            <option value="Card">Card</option>
          </select>
        </div>
        <div class="form-group full">
          <label>Notes / Receipt Ref</label>
          <input class="input" name="notes" placeholder="e.g. 2nd Installment" />
        </div>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Add Payment</button>
      </div>
    </form>`
  );

  document.getElementById("payFeeForm").onsubmit = async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target).entries());
    try {
      await api(`/api/fees/${feeId}/payments`, { method: "POST", body: JSON.stringify(body) });
      toast("Installment payment recorded");
      closeModal();
      await loadFees();
      if (state.view === "dashboard") await loadDashboard();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

function openEditFeeModal(feeId) {
  const f = state.fees.find((x) => x.id === feeId);
  if (!f) return;
  openModal(
    `Edit Fee Record — ${f.student_name}`,
    `<form id="editFeeForm">
      <div class="form-grid">
        <div class="form-group full">
          <label>Fee Title *</label>
          <input class="input" name="title" required value="${esc(f.title)}" />
        </div>
        <div class="form-group">
          <label>Total Fee Amount (₹) *</label>
          <input class="input" type="number" step="0.01" min="0" name="amount" required value="${f.amount}" />
        </div>
        <div class="form-group">
          <label>Total Paid So Far (₹)</label>
          <input class="input" type="number" step="0.01" min="0" name="paid_amount" required value="${f.paid_amount}" />
        </div>
        <div class="form-group">
          <label>Due Date *</label>
          <input class="input" type="date" name="due_date" required value="${esc(f.due_date)}" />
        </div>
        <div class="form-group">
          <label>Payment Method</label>
          <select class="input" name="payment_method">
            ${["", "Cash", "UPI / Online", "Bank Transfer", "Card"]
              .map((m) => `<option value="${m}" ${f.payment_method === m ? "selected" : ""}>${m || "-- None --"}</option>`)
              .join("")}
          </select>
        </div>
        <div class="form-group full">
          <label>Notes</label>
          <input class="input" name="notes" value="${esc(f.notes || "")}" />
        </div>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button type="submit" class="btn btn-primary">Save Changes</button>
      </div>
    </form>`
  );

  document.getElementById("editFeeForm").onsubmit = async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target).entries());
    try {
      await api(`/api/fees/${feeId}`, { method: "PUT", body: JSON.stringify(body) });
      toast("Fee record updated");
      closeModal();
      await loadFees();
      if (state.view === "dashboard") await loadDashboard();
    } catch (err) {
      toast(err.message, true);
    }
  };
}

function buildFeeSlipHTML(f) {
  const balance = Math.max(0, Number(f.amount) - Number(f.paid_amount));
  const slipType = f.status === "Paid" ? "FEE PAYMENT RECEIPT" : "FEE DEMAND / PAYMENT SLIP";
  const stampClass = f.status.toLowerCase();

  return `
    <div class="fee-slip">
      <div class="slip-header">
        <div>
          <div class="slip-brand">PIONEER ACADEMY</div>
          <div class="slip-subtitle">${slipType}</div>
        </div>
        <div class="slip-meta">
          <div><strong>Slip No:</strong> PA-${String(f.id).padStart(4, "0")}</div>
          <div><strong>Issued:</strong> ${todayISO()}</div>
          <span class="slip-stamp ${stampClass}">${esc(f.status)}</span>
        </div>
      </div>

      <div class="slip-info-grid">
        <div><strong>Student Name:</strong> ${esc(f.student_name)}</div>
        <div><strong>Roll No:</strong> ${esc(f.roll_no)}</div>
        <div><strong>Class / Course:</strong> ${esc(f.course_name || "—")}</div>
        <div><strong>Phone:</strong> ${esc(f.student_phone || f.guardian_phone || "—")}</div>
        <div><strong>Guardian:</strong> ${esc(f.guardian_name || "—")}</div>
        <div><strong>Due Date:</strong> ${esc(f.due_date)}</div>
      </div>

      <table class="slip-table">
        <thead>
          <tr>
            <th>Description</th>
            <th style="text-align:right">Total Fee</th>
            <th style="text-align:right">Paid</th>
            <th style="text-align:right">Balance Due</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>${esc(f.title)}</td>
            <td style="text-align:right">${money(f.amount)}</td>
            <td style="text-align:right">${money(f.paid_amount)}</td>
            <td style="text-align:right"><strong>${money(balance)}</strong></td>
          </tr>
        </tbody>
      </table>

      <div style="font-size:12.5px;color:#334155;display:grid;gap:4px">
        <div><strong>Latest Payment Method:</strong> ${esc(f.payment_method || "Not yet paid")} &nbsp;|&nbsp; <strong>Latest Payment Date:</strong> ${esc(f.paid_date || "—")}</div>
        ${f.notes ? `<div><strong>Notes:</strong> ${esc(f.notes)}</div>` : ""}
      </div>

      ${f.payments && f.payments.length ? `
      <div style="margin-top:12px">
        <div style="font-size:12px;font-weight:700;margin-bottom:6px;color:#334155">INSTALLMENT / PAYMENT HISTORY</div>
        <table class="slip-table" style="margin-bottom:6px">
          <thead>
            <tr>
              <th>Date</th>
              <th>Method</th>
              <th>Notes</th>
              <th style="text-align:right">Amount Paid</th>
            </tr>
          </thead>
          <tbody>
            ${f.payments.map((p) => `
              <tr>
                <td>${esc(p.payment_date)}</td>
                <td>${esc(p.payment_method || "—")}</td>
                <td>${esc(p.notes || "—")}</td>
                <td style="text-align:right">${money(p.amount)}</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>` : ""}

      <div class="slip-signatures">
        <div class="slip-sig-line">Student / Parent Signature</div>
        <div class="slip-sig-line">Authorized Signatory (Pioneer Academy)</div>
      </div>
    </div>
  `;
}

function printFeeSlip(feeId) {
  const f = state.fees.find((x) => x.id === feeId);
  if (!f) return;
  document.getElementById("printSlipArea").innerHTML = buildFeeSlipHTML(f);
  window.print();
}

function openFeeSlipModal(feeId) {
  const f = state.fees.find((x) => x.id === feeId);
  if (!f) return;
  openModal(
    `Fee Slip — ${f.student_name}`,
    `${buildFeeSlipHTML(f)}
    <div class="modal-actions">
      <button class="btn btn-secondary" onclick="closeModal()">Close</button>
      <button class="btn btn-primary" onclick="printFeeSlip(${f.id})">Download PDF / Print Slip</button>
    </div>`
  );
}

async function deleteFee(id) {
  if (!confirm("Delete this fee record?")) return;
  try {
    await api(`/api/fees/${id}`, { method: "DELETE" });
    toast("Fee record deleted");
    await loadFees();
  } catch (err) {
    toast(err.message, true);
  }
}

// --- Attendance ---
async function loadAttendanceView() {
  const dateInput = document.getElementById("attDateInput");
  if (!dateInput.value) dateInput.value = todayISO();
  if (!state.courses.length) await loadCourses();
  await loadAttendanceSheet();
  await loadAttendanceReport();
}

async function loadAttendanceSheet() {
  const courseId = document.getElementById("attCourseSelect").value || "all";
  const attDate = document.getElementById("attDateInput").value || todayISO();
  const data = await api(`/api/attendance?course_id=${encodeURIComponent(courseId)}&date=${attDate}`);
  state.attendanceSheet = data.students.map((s) => ({
    ...s,
    status: s.status === "Unmarked" ? "Present" : s.status,
  }));
  renderAttendanceSheet();
}

function renderAttendanceSheet() {
  const tbody = document.getElementById("attendanceMarkBody");
  if (!state.attendanceSheet.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="muted">No active students found.</td></tr>`;
    return;
  }
  const statuses = ["Present", "Late", "Absent", "Excused"];
  tbody.innerHTML = state.attendanceSheet
    .map(
      (s, idx) => `
      <tr>
        <td><strong>${esc(s.roll_no)}</strong></td>
        <td>
          <strong>${esc(s.full_name)}</strong>
          <div class="muted">${esc(s.course_name || "Unassigned")}</div>
        </td>
        <td>
          <div class="att-radio-group">
            ${statuses
              .map(
                (st) => `
              <button type="button"
                class="att-pill ${s.status === st ? `selected-${st}` : ""}"
                onclick="setAttStatus(${idx}, '${st}')">${st}</button>`
              )
              .join("")}
          </div>
        </td>
        <td>
          <input class="input" style="width:100%" value="${esc(s.remarks)}"
            placeholder="Optional remarks..."
            oninput="state.attendanceSheet[${idx}].remarks = this.value" />
        </td>
      </tr>`
    )
    .join("");
}

function setAttStatus(idx, status) {
  state.attendanceSheet[idx].status = status;
  renderAttendanceSheet();
}

async function saveAttendance() {
  const courseId = document.getElementById("attCourseSelect").value || "all";
  const attDate = document.getElementById("attDateInput").value || todayISO();
  if (!state.attendanceSheet.length) return;
  try {
    const res = await api("/api/attendance/bulk", {
      method: "POST",
      body: JSON.stringify({
        course_id: courseId === "all" ? "all" : Number(courseId),
        date: attDate,
        records: state.attendanceSheet.map((s) => ({
          student_id: s.student_id,
          course_id: s.course_id,
          status: s.status,
          remarks: s.remarks,
        })),
      }),
    });
    toast(`Saved attendance for ${res.saved} students (${res.date})`);
    await loadAttendanceReport();
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadAttendanceReport() {
  const courseId = document.getElementById("attReportCourseFilter").value;
  const params = courseId ? `?course_id=${courseId}` : "";
  state.attendanceReport = await api(`/api/attendance/report${params}`);
  const tbody = document.getElementById("attendanceReportBody");
  if (!state.attendanceReport.length) {
    tbody.innerHTML = `<tr><td colspan="10" class="muted">No attendance records yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.attendanceReport
    .map((r) => {
      const pct = Number(r.attendance_pct || 0);
      const barColor = pct >= 75 ? "#059669" : pct >= 50 ? "#d97706" : "#dc2626";
      return `
      <tr>
        <td><strong>${esc(r.roll_no)}</strong></td>
        <td><strong>${esc(r.full_name)}</strong></td>
        <td>${esc(r.course_name || "—")}</td>
        <td><span class="badge badge-success">${r.present_days}</span></td>
        <td><span class="badge badge-warning">${r.late_days}</span></td>
        <td><span class="badge badge-danger">${r.absent_days}</span></td>
        <td><span class="badge badge-info">${r.excused_days}</span></td>
        <td><strong>${r.total_days}</strong></td>
        <td>
          <div class="att-bar-wrap">
            <div class="att-bar-track"><div class="att-bar-fill" style="width:${pct}%;background:${barColor}"></div></div>
            <strong>${pct}%</strong>
          </div>
        </td>
        <td>
          <button class="btn btn-secondary btn-sm" onclick="openStudentAttendanceModal(${r.student_id})">View Log</button>
        </td>
      </tr>`;
    })
    .join("");
}

async function openStudentAttendanceModal(studentId) {
  try {
    const data = await api(`/api/attendance/student/${studentId}`);
    const s = data.student;
    const sum = data.summary;
    const rowsHtml = data.logs.length
      ? data.logs
          .map(
            (l) => `
          <tr>
            <td>${esc(l.date)}</td>
            <td>${esc(l.course_name || "—")}</td>
            <td>${statusBadge(l.status)}</td>
            <td>${esc(l.remarks || "—")}</td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="4" class="muted">No attendance marked for this student yet.</td></tr>`;

    openModal(
      `Attendance Record — ${s.full_name} (${s.roll_no})`,
      `<div class="fee-breakdown" style="margin-bottom:14px">
        <div>Class / Course: <strong>${esc(s.course_name || "Unassigned")}</strong></div>
        <div>Attendance Rate: <strong>${sum.attendance_pct}%</strong></div>
        <div>Present: <strong>${sum.present}</strong> &nbsp;|&nbsp; Late: <strong>${sum.late}</strong></div>
        <div>Absent: <strong>${sum.absent}</strong> &nbsp;|&nbsp; Excused: <strong>${sum.excused}</strong></div>
      </div>
      <div class="table-wrap" style="max-height:320px;overflow-y:auto">
        <table>
          <thead>
            <tr>
              <th>Date</th>
              <th>Class</th>
              <th>Status</th>
              <th>Remarks</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
      <div class="modal-actions">
        <button class="btn btn-primary" onclick="closeModal()">Close</button>
      </div>`
    );
  } catch (err) {
    toast(err.message, true);
  }
}

// --- Event Wiring ---
document.addEventListener("DOMContentLoaded", async () => {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.onclick = () => switchView(btn.dataset.view);
  });
  document.querySelectorAll("[data-jump]").forEach((btn) => {
    btn.onclick = () => switchView(btn.dataset.jump);
  });
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".att-pane").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`att-tab-${btn.dataset.attTab}`).classList.add("active");
    };
  });

  document.getElementById("menuToggle").onclick = () => {
    document.getElementById("sidebar").classList.toggle("open");
  };
  document.getElementById("modalCloseBtn").onclick = closeModal;
  document.getElementById("modalBackdrop").onclick = (e) => {
    if (e.target.id === "modalBackdrop") closeModal();
  };

  document.getElementById("quickAddStudentBtn").onclick = () => openStudentModal();
  document.getElementById("addStudentBtn").onclick = () => openStudentModal();
  document.getElementById("quickMarkAttBtn").onclick = () => switchView("attendance");
  document.getElementById("addCourseBtn").onclick = () => openCourseModal();
  document.getElementById("addFeeBtn").onclick = () => openNewFeeModal();
  document.getElementById("generateFeesBtn").onclick = () => openGenerateFeesModal();

  document.getElementById("studentSearch").oninput = loadStudents;
  document.getElementById("studentCourseFilter").onchange = loadStudents;
  document.getElementById("studentStatusFilter").onchange = loadStudents;

  document.getElementById("feeSearch").oninput = loadFees;
  document.getElementById("feeStatusFilter").onchange = loadFees;
  document.getElementById("feeCourseFilter").onchange = loadFees;

  document.getElementById("attCourseSelect").onchange = loadAttendanceSheet;
  document.getElementById("attDateInput").onchange = loadAttendanceSheet;
  document.getElementById("attReportCourseFilter").onchange = loadAttendanceReport;
  document.getElementById("markAllPresentBtn").onclick = () => {
    state.attendanceSheet.forEach((s) => (s.status = "Present"));
    renderAttendanceSheet();
  };
  document.getElementById("saveAttendanceBtn").onclick = saveAttendance;

  document.getElementById("exportStudentsBtn").onclick = () => {
    downloadCSV(
      "students.csv",
      ["Roll No", "Full Name", "Course", "Email", "Phone", "Guardian", "Attendance %", "Pending Fees", "Status"],
      state.students.map((s) => [s.roll_no, s.full_name, s.course_name, s.email, s.phone, s.guardian_name, s.attendance_pct, s.pending_fees, s.status])
    );
  };
  document.getElementById("exportFeesBtn").onclick = () => {
    downloadCSV(
      "fees.csv",
      ["Roll No", "Student", "Course", "Title", "Due Date", "Total", "Paid", "Status", "Paid Date", "Method"],
      state.fees.map((f) => [f.roll_no, f.student_name, f.course_name, f.title, f.due_date, f.amount, f.paid_amount, f.status, f.paid_date, f.payment_method])
    );
  };
  document.getElementById("exportAttReportBtn").onclick = () => {
    downloadCSV(
      "attendance_report.csv",
      ["Roll No", "Student", "Course", "Present", "Late", "Absent", "Excused", "Total Days", "Rate %"],
      state.attendanceReport.map((r) => [r.roll_no, r.full_name, r.course_name, r.present_days, r.late_days, r.absent_days, r.excused_days, r.total_days, r.attendance_pct])
    );
  };

  document.getElementById("loginForm").onsubmit = async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("loginError");
    errEl.textContent = "";
    const body = Object.fromEntries(new FormData(e.target).entries());
    try {
      await api("/api/auth/login", { method: "POST", body: JSON.stringify(body) });
      showApp();
      await loadCourses();
      await loadDashboard();
    } catch (err) {
      errEl.textContent = err.message;
    }
  };

  document.getElementById("logoutBtn").onclick = async () => {
    await api("/api/auth/logout", { method: "POST" });
    showLogin();
  };

  try {
    await api("/api/auth/me");
    showApp();
    await loadCourses();
    await loadDashboard();
  } catch {
    showLogin();
  }
});
