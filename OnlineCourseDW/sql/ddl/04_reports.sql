USE OnlineCourseDW;
GO

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'rpt')
BEGIN
    EXEC('CREATE SCHEMA rpt');
END
GO

-- ============================================================================
-- VIEW 1: DRILL-ACROSS THEO KHÓA HỌC (Ghép 3 Fact: Đăng ký + Video + Bài tập)
-- Dùng cho: Quản trị viên & Giảng viên
-- ============================================================================
CREATE OR ALTER VIEW rpt.vw_Course_DrillAcross
AS
WITH TeacherAgg AS (
    SELECT
        bct.CourseKey,
        STRING_AGG(CAST(dt.TeacherId AS NVARCHAR(MAX)), ', ') AS TeacherIds,
        STRING_AGG(CAST(COALESCE(NULLIF(LTRIM(RTRIM(dt.NameEnglish)), ''), dt.TeacherName) AS NVARCHAR(MAX)), ', ') AS TeacherNames
    FROM gold.BridgeCourseTeacher bct
    JOIN gold.DimTeacher dt ON bct.TeacherKey = dt.TeacherKey
    GROUP BY bct.CourseKey
),
SchoolAgg AS (
    SELECT
        bcs.CourseKey,
        STRING_AGG(CAST(COALESCE(NULLIF(LTRIM(RTRIM(ds.NameEnglish)), ''), ds.SchoolName) AS NVARCHAR(MAX)), ', ') AS SchoolNames
    FROM gold.BridgeCourseSchool bcs
    JOIN gold.DimSchool ds ON bcs.SchoolKey = ds.SchoolKey
    GROUP BY bcs.CourseKey
),
FieldAgg AS (
    SELECT
        bcf.CourseKey,
        STRING_AGG(CAST(df.FieldName AS NVARCHAR(MAX)), ', ') AS FieldNames
    FROM gold.BridgeCourseField bcf
    JOIN gold.DimField df ON bcf.FieldKey = df.FieldKey
    GROUP BY bcf.CourseKey
),
EnrollAgg AS (
    SELECT
        fe.CourseKey,
        SUM(fe.EnrollmentCount) AS TotalEnrollments,
        COUNT(DISTINCT du.UserId) AS EnrolledUsers
    FROM gold.FactEnrollment fe
    JOIN gold.DimUser du ON fe.UserKey = du.UserKey
    GROUP BY fe.CourseKey
),
VideoAgg AS (
    SELECT
        bcr.CourseKey,
        SUM(fvs.SegmentCount) AS TotalVideoSegments,
        COUNT(DISTINCT du.UserId) AS VideoActiveUsers,
        ROUND(SUM(CASE WHEN fvs.EndPoint > fvs.StartPoint THEN fvs.EndPoint - fvs.StartPoint ELSE 0 END) / 60.0, 2) AS TotalWatchMinutes,
        ROUND(AVG(CAST(fvs.Speed AS FLOAT)), 2) AS AvgPlaybackSpeed
    FROM gold.FactVideoSegment fvs
    JOIN gold.BridgeCourseResource bcr ON fvs.ResourceKey = bcr.ResourceKey
    JOIN gold.DimUser du ON fvs.UserKey = du.UserKey
    GROUP BY bcr.CourseKey
),
ProblemAgg AS (
    SELECT
        bcp.CourseKey,
        SUM(fps.SubmissionCount) AS TotalSubmissions,
        SUM(CASE WHEN fps.IsCorrect = 1 THEN 1 ELSE 0 END) AS CorrectSubmissions,
        COUNT(DISTINCT du.UserId) AS ProblemActiveUsers,
        ROUND(AVG(CAST(fps.Score AS FLOAT)), 2) AS AvgScore,
        ROUND(AVG(CAST(fps.Attempts AS FLOAT)), 2) AS AvgAttempts
    FROM gold.FactProblemSubmission fps
    JOIN gold.BridgeCourseProblem bcp ON fps.ProblemKey = bcp.ProblemKey
    JOIN gold.DimUser du ON fps.UserKey = du.UserKey
    GROUP BY bcp.CourseKey
)
SELECT
    dc.CourseKey,
    dc.CourseId,
    dc.CourseName,
    COALESCE(ta.TeacherIds, '') AS TeacherIds,
    COALESCE(ta.TeacherNames, N'Chưa cập nhật') AS TeacherNames,
    COALESCE(sa.SchoolNames, N'Chưa cập nhật') AS SchoolNames,
    COALESCE(fa.FieldNames, N'Chưa phân loại') AS FieldNames,
    COALESCE(ea.TotalEnrollments, 0) AS TotalEnrollments,
    COALESCE(ea.EnrolledUsers, 0) AS EnrolledUsers,
    COALESCE(va.TotalVideoSegments, 0) AS TotalVideoSegments,
    COALESCE(va.VideoActiveUsers, 0) AS VideoActiveUsers,
    COALESCE(va.TotalWatchMinutes, 0.0) AS TotalWatchMinutes,
    COALESCE(va.AvgPlaybackSpeed, 1.0) AS AvgPlaybackSpeed,
    COALESCE(pa.TotalSubmissions, 0) AS TotalSubmissions,
    COALESCE(pa.CorrectSubmissions, 0) AS CorrectSubmissions,
    CASE
        WHEN COALESCE(pa.TotalSubmissions, 0) = 0 THEN 0.0
        ELSE ROUND(pa.CorrectSubmissions * 100.0 / pa.TotalSubmissions, 2)
    END AS AccuracyRatePct,
    COALESCE(pa.AvgScore, 0.0) AS AvgScore,
    COALESCE(pa.AvgAttempts, 0.0) AS AvgAttempts
FROM gold.DimCourse dc
LEFT JOIN TeacherAgg ta ON dc.CourseKey = ta.CourseKey
LEFT JOIN SchoolAgg sa ON dc.CourseKey = sa.CourseKey
LEFT JOIN FieldAgg fa ON dc.CourseKey = fa.CourseKey
LEFT JOIN EnrollAgg ea ON dc.CourseKey = ea.CourseKey
LEFT JOIN VideoAgg va ON dc.CourseKey = va.CourseKey
LEFT JOIN ProblemAgg pa ON dc.CourseKey = pa.CourseKey;
GO

-- ============================================================================
-- VIEW 2: DRILL-DOWN THỜI GIAN & DRILL-ACROSS 3 FACT THEO NGÀY
-- Dùng cho: Quản trị viên (Năm -> Quý -> Tháng -> Ngày)
-- ============================================================================
CREATE OR ALTER VIEW rpt.vw_Time_DrillDown
AS
WITH EnrollByDate AS (
    SELECT DateKey, SUM(EnrollmentCount) AS Enrollments
    FROM gold.FactEnrollment
    GROUP BY DateKey
),
VideoByDate AS (
    SELECT
        DateKey,
        SUM(SegmentCount) AS VideoSegments,
        ROUND(SUM(CASE WHEN EndPoint > StartPoint THEN EndPoint - StartPoint ELSE 0 END) / 60.0, 2) AS WatchMinutes
    FROM gold.FactVideoSegment
    GROUP BY DateKey
),
ProblemByDate AS (
    SELECT
        DateKey,
        SUM(SubmissionCount) AS Submissions,
        SUM(CASE WHEN IsCorrect = 1 THEN 1 ELSE 0 END) AS CorrectSubmissions,
        ROUND(AVG(CAST(Score AS FLOAT)), 2) AS AvgScore
    FROM gold.FactProblemSubmission
    GROUP BY DateKey
)
SELECT
    dd.DateKey,
    dd.DateValue,
    dd.CalendarYear,
    dd.CalendarQuarter,
    dd.CalendarMonth,
    dd.MonthName,
    dd.DayOfMonth,
    dd.DayOfWeek,
    dd.IsWeekend,
    COALESCE(e.Enrollments, 0) AS Enrollments,
    COALESCE(v.VideoSegments, 0) AS VideoSegments,
    COALESCE(v.WatchMinutes, 0.0) AS WatchMinutes,
    COALESCE(p.Submissions, 0) AS Submissions,
    COALESCE(p.CorrectSubmissions, 0) AS CorrectSubmissions,
    COALESCE(p.AvgScore, 0.0) AS AvgScore
FROM gold.DimDate dd
LEFT JOIN EnrollByDate e ON dd.DateKey = e.DateKey
LEFT JOIN VideoByDate v ON dd.DateKey = v.DateKey
LEFT JOIN ProblemByDate p ON dd.DateKey = p.DateKey
WHERE e.DateKey IS NOT NULL OR v.DateKey IS NOT NULL OR p.DateKey IS NOT NULL;
GO

-- ============================================================================
-- VIEW 3: DRILL-DOWN NỘI DUNG KHÓA HỌC (Khóa học -> Chương -> Video / Bài tập)
-- Dùng cho: Giảng viên
-- ============================================================================
CREATE OR ALTER VIEW rpt.vw_CourseContent_DrillDown
AS
WITH TeacherAgg AS (
    SELECT
        bct.CourseKey,
        STRING_AGG(CAST(dt.TeacherId AS NVARCHAR(MAX)), ', ') AS TeacherIds
    FROM gold.BridgeCourseTeacher bct
    JOIN gold.DimTeacher dt ON bct.TeacherKey = dt.TeacherKey
    GROUP BY bct.CourseKey
),
VideoStats AS (
    SELECT
        ResourceKey,
        SUM(SegmentCount) AS InteractionCount,
        COUNT(DISTINCT UserKey) AS UniqueLearners,
        ROUND(SUM(CASE WHEN EndPoint > StartPoint THEN EndPoint - StartPoint ELSE 0 END) / 60.0, 2) AS WatchMinutes,
        ROUND(AVG(CAST(Speed AS FLOAT)), 2) AS AvgSpeed
    FROM gold.FactVideoSegment
    GROUP BY ResourceKey
),
ProblemStats AS (
    SELECT
        ProblemKey,
        SUM(SubmissionCount) AS InteractionCount,
        COUNT(DISTINCT UserKey) AS UniqueLearners,
        ROUND(SUM(CASE WHEN IsCorrect = 1 THEN 1 ELSE 0 END) * 100.0 / NULLIF(SUM(SubmissionCount), 0), 2) AS AccuracyRatePct,
        ROUND(AVG(CAST(Attempts AS FLOAT)), 2) AS AvgAttempts
    FROM gold.FactProblemSubmission
    GROUP BY ProblemKey
)
SELECT
    dc.CourseKey,
    dc.CourseId,
    dc.CourseName,
    COALESCE(ta.TeacherIds, '') AS TeacherIds,
    COALESCE(NULLIF(LTRIM(RTRIM(dr.Chapter)), ''), N'Chưa phân chương') AS Chapter,
    N'Video bài giảng' AS ContentType,
    dr.ResourceId AS ContentId,
    dr.ResourceName AS ContentName,
    COALESCE(vs.InteractionCount, 0) AS InteractionCount,
    COALESCE(vs.UniqueLearners, 0) AS UniqueLearners,
    COALESCE(vs.WatchMinutes, 0.0) AS WatchMinutes,
    COALESCE(vs.AvgSpeed, 1.0) AS AvgSpeed,
    NULL AS AccuracyRatePct,
    NULL AS AvgAttempts
FROM gold.BridgeCourseResource bcr
JOIN gold.DimCourse dc ON bcr.CourseKey = dc.CourseKey
JOIN gold.DimResource dr ON bcr.ResourceKey = dr.ResourceKey
LEFT JOIN TeacherAgg ta ON dc.CourseKey = ta.CourseKey
LEFT JOIN VideoStats vs ON dr.ResourceKey = vs.ResourceKey
WHERE dr.ResourceType = 'video'

UNION ALL

SELECT
    dc.CourseKey,
    dc.CourseId,
    dc.CourseName,
    COALESCE(ta.TeacherIds, '') AS TeacherIds,
    N'Bài tập đánh giá' AS Chapter,
    N'Bài tập trắc nghiệm' AS ContentType,
    dp.ProblemId AS ContentId,
    dp.ProblemId AS ContentName,
    COALESCE(ps.InteractionCount, 0) AS InteractionCount,
    COALESCE(ps.UniqueLearners, 0) AS UniqueLearners,
    NULL AS WatchMinutes,
    NULL AS AvgSpeed,
    COALESCE(ps.AccuracyRatePct, 0.0) AS AccuracyRatePct,
    COALESCE(ps.AvgAttempts, 0.0) AS AvgAttempts
FROM gold.BridgeCourseProblem bcp
JOIN gold.DimCourse dc ON bcp.CourseKey = dc.CourseKey
JOIN gold.DimProblem dp ON bcp.ProblemKey = dp.ProblemKey
LEFT JOIN TeacherAgg ta ON dc.CourseKey = ta.CourseKey
LEFT JOIN ProblemStats ps ON dp.ProblemKey = ps.ProblemKey;
GO

-- ============================================================================
-- VIEW 4: DRILL-ACROSS TIẾN ĐỘ CÁ NHÂN HỌC VIÊN THEO TỪNG KHÓA HỌC
-- Dùng cho: Học viên
-- ============================================================================
CREATE OR ALTER VIEW rpt.vw_UserCourse_Progress
AS
WITH UserCourseBase AS (
    SELECT DISTINCT du.UserId, fe.CourseKey
    FROM gold.FactEnrollment fe
    JOIN gold.DimUser du ON fe.UserKey = du.UserKey
    UNION
    SELECT DISTINCT du.UserId, bcr.CourseKey
    FROM gold.FactVideoSegment fvs
    JOIN gold.DimUser du ON fvs.UserKey = du.UserKey
    JOIN gold.BridgeCourseResource bcr ON fvs.ResourceKey = bcr.ResourceKey
    UNION
    SELECT DISTINCT du.UserId, bcp.CourseKey
    FROM gold.FactProblemSubmission fps
    JOIN gold.DimUser du ON fps.UserKey = du.UserKey
    JOIN gold.BridgeCourseProblem bcp ON fps.ProblemKey = bcp.ProblemKey
),
UserVideo AS (
    SELECT
        du.UserId,
        bcr.CourseKey,
        SUM(fvs.SegmentCount) AS VideoSegments,
        ROUND(SUM(CASE WHEN fvs.EndPoint > fvs.StartPoint THEN fvs.EndPoint - fvs.StartPoint ELSE 0 END) / 60.0, 2) AS WatchMinutes,
        ROUND(AVG(CAST(fvs.Speed AS FLOAT)), 2) AS AvgSpeed
    FROM gold.FactVideoSegment fvs
    JOIN gold.DimUser du ON fvs.UserKey = du.UserKey
    JOIN gold.BridgeCourseResource bcr ON fvs.ResourceKey = bcr.ResourceKey
    GROUP BY du.UserId, bcr.CourseKey
),
UserProblem AS (
    SELECT
        du.UserId,
        bcp.CourseKey,
        SUM(fps.SubmissionCount) AS Submissions,
        SUM(CASE WHEN fps.IsCorrect = 1 THEN 1 ELSE 0 END) AS CorrectSubmissions,
        ROUND(AVG(CAST(fps.Score AS FLOAT)), 2) AS AvgScore
    FROM gold.FactProblemSubmission fps
    JOIN gold.DimUser du ON fps.UserKey = du.UserKey
    JOIN gold.BridgeCourseProblem bcp ON fps.ProblemKey = bcp.ProblemKey
    GROUP BY du.UserId, bcp.CourseKey
)
SELECT
    base.UserId,
    dc.CourseKey,
    dc.CourseId,
    dc.CourseName,
    COALESCE(uv.VideoSegments, 0) AS VideoSegments,
    COALESCE(uv.WatchMinutes, 0.0) AS WatchMinutes,
    COALESCE(uv.AvgSpeed, 1.0) AS AvgSpeed,
    COALESCE(up.Submissions, 0) AS Submissions,
    COALESCE(up.CorrectSubmissions, 0) AS CorrectSubmissions,
    CASE
        WHEN COALESCE(up.Submissions, 0) = 0 THEN 0.0
        ELSE ROUND(up.CorrectSubmissions * 100.0 / up.Submissions, 2)
    END AS AccuracyRatePct,
    COALESCE(up.AvgScore, 0.0) AS AvgScore
FROM UserCourseBase base
JOIN gold.DimCourse dc ON base.CourseKey = dc.CourseKey
LEFT JOIN UserVideo uv ON base.UserId = uv.UserId AND base.CourseKey = uv.CourseKey
LEFT JOIN UserProblem up ON base.UserId = up.UserId AND base.CourseKey = up.CourseKey;
GO

-- ============================================================================
-- VIEW 5: DRILL-DOWN TỔ CHỨC (Trường đào tạo -> Lĩnh vực -> Khóa học)
-- Dùng cho: Quản trị viên
-- ============================================================================

CREATE OR ALTER VIEW rpt.vw_SchoolField_Summary
AS
SELECT
    ds.SchoolKey,
    ds.SchoolId,
    COALESCE(NULLIF(LTRIM(RTRIM(ds.NameEnglish)), ''), ds.SchoolName) AS SchoolName,
    df.FieldKey,
    COALESCE(df.FieldName, N'Uncategorized') AS FieldName,
    vc.CourseKey,
    vc.CourseId,
    vc.CourseName,
    vc.TotalEnrollments,
    vc.TotalWatchMinutes,
    vc.TotalSubmissions,
    vc.AccuracyRatePct,
    vc.AvgScore
FROM gold.BridgeCourseSchool bcs
JOIN gold.DimSchool ds ON bcs.SchoolKey = ds.SchoolKey
LEFT JOIN gold.BridgeCourseField bcf ON bcs.CourseKey = bcf.CourseKey
LEFT JOIN gold.DimField df ON bcf.FieldKey = df.FieldKey
JOIN rpt.vw_Course_DrillAcross vc ON bcs.CourseKey = vc.CourseKey;
GO