"""在回环地址预览已构建的前端。数据固定，仅用于文档截图。"""
import argparse
from datetime import date, datetime, timedelta
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
PREVIEWS = {
    "user": (ROOT / "ai_interviewer_front/build/web", 18081),
    "admin": (ROOT / "ai_interviewer_admin_front/dist", 18091),
}
TIMESTAMP = (datetime.now() - timedelta(minutes=12)).isoformat(timespec="seconds")
USER = {"id": 1, "username": "demo", "nickname": "演示候选人", "roles": ["ROLE_USER"]}
ADMIN = {"id": 2, "username": "demo-operator", "nickname": "演示管理员"}
JOBS = [
    {"id": 1, "title": "Java 后端开发", "company": "示例岗位", "skills": ["Spring Boot", "PostgreSQL"]},
    {"id": 2, "title": "前端开发", "company": "示例岗位", "skills": ["React", "TypeScript"]},
    {"id": 3, "title": "数据工程师", "company": "示例岗位", "skills": ["Python", "SQL"]},
]
COUNTS = (1, 2, 0, 2, 3, 2, 1, 3, 2, 4, 1, 3, 4, 2)
TREND = [
    {"date": (date.today() - timedelta(days=len(COUNTS) - 1 - index)).isoformat(), "count": count}
    for index, count in enumerate(COUNTS)
]
SCORES = [
    {"range": label, "count": count, "percentage": count * 100 / 22}
    for label, count in (("0–59", 1), ("60–69", 3), ("70–79", 6), ("80–89", 10), ("90–100", 2))
]
QUESTIONS = [
    ("ai", "请介绍一次你独立排查并解决的性能问题。"),
    ("user", "在一个示例订单系统中，我通过慢查询日志发现订单列表响应变慢。分析执行计划后，我调整了联合索引，并用相同请求对比优化前后的 P95 延迟。"),
    ("ai", "如果优化上线后发现写入延迟上涨，你会如何验证原因并制定回滚条件？"),
]
REPORT = {
    "overallScore": 86, "technicalScore": 89, "communicationScore": 85, "logicScore": 88,
    "experienceScore": 82, "summary": "能说明分析过程和验证方法，建议补充分阶段上线与回滚条件。",
    "strengths": "能从监控发现变化并结合执行计划定位问题。\n能用同一组请求验证优化效果。",
    "weaknesses": "补充写入开销的观测指标。\n提前定义可执行的回滚阈值。",
    "recommendation": "继续练习", "recommendationText": "下一次重点练习发布和回滚决策。",
    "totalQuestions": 8, "answeredQuestions": 8, "durationMinutes": 24,
    "candidateName": USER["nickname"], "jobTitle": JOBS[0]["title"], "createdAt": TIMESTAMP,
}
PREVIEW_TOKEN = "preview-session"


def page(records):
    return {"current": 1, "size": 10, "pages": 1, "total": len(records), "records": records}


def job_for(lineage):
    return JOBS[int(lineage.rsplit("-", 1)[-1]) - 1]


def branch_data(lineage, branch, completed):
    return {
        "lineageId": lineage, "branchId": branch, "branchLabel": "原始分支",
        "stage": "COMPLETED" if completed else "TECHNICAL_QNA", "status": 2 if completed else 1,
        "branchVersion": 4 if completed else 3, "progress": 100 if completed else 60,
        "ownedAssessmentCount": 2, "totalAssessmentCount": 2,
        "completedScore": 86 if completed else None,
    }


class PreviewHandler(SimpleHTTPRequestHandler):
    completed = {"branch-2", "branch-3"}

    def __init__(self, *args, directory, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith(("/api/v1/", "/admin/")):
            self.respond(path)
        else:
            super().do_GET()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        if length > 65_536:
            self.send_error(413)
            return
        try:
            request = json.loads(self.rfile.read(length)) if length else {}
        except ValueError:
            self.send_error(400)
            return
        self.respond(urlsplit(self.path).path, request)

    def respond(self, path, request=None):
        try:
            data = self.response_data(path, request)
        except KeyError:
            self.send_error(404, "No preview data for this route")
            return
        body = json.dumps({"code": 200, "message": "ok", "data": data}, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def response_data(self, path, request):
        if path == "/api/v1/auth/login":
            return {"accessToken": PREVIEW_TOKEN, "refreshToken": PREVIEW_TOKEN, "user": USER}
        if path == "/admin/auth/login":
            return {"accessToken": PREVIEW_TOKEN, "tokenType": "Bearer", "admin": ADMIN, "roles": ["ROLE_ADMIN"]}
        if path == "/api/v1/interviews/lineages":
            return page([self.lineage_row(index) for index in (1, 2, 3)])
        if path.startswith("/api/v1/interviews/lineages/") and path.endswith("/tree"):
            lineage = path.split("/")[-2]
            branch = lineage.replace("lineage", "branch")
            return {
                "lineageId": lineage, "rootBranchId": branch, "focusedBranchId": branch,
                "nodes": [
                    branch_data(lineage, branch, branch in self.completed),
                    {**branch_data(lineage, branch + "-alternative", True), "branchLabel": "补答分支",
                     "parentBranchId": branch, "forkPointMessageId": 1},
                ],
            }
        if path.startswith("/api/v1/interviews/branches/"):
            return self.branch_response(path, request)
        if path.startswith("/api/v1/evaluations/") and path != "/api/v1/evaluations/statistics":
            return {**REPORT, "sessionId": path.rsplit("/", 1)[-1]}
        fixtures = {
            "/api/v1/users/me": USER,
            "/api/v1/jobs": JOBS,
            "/api/v1/jobs/search": JOBS,
            "/api/v1/interviews/my/stats": {
                "totalLineages": 9, "activeLineages": 1, "latestActivityAt": TIMESTAMP, "dailyTrend": TREND,
            },
            "/api/v1/evaluations/statistics": {
                "totalInterviews": 9, "completedInterviews": 8, "averageScore": 84, "scoreDistribution": SCORES,
            },
            "/api/v1/notifications": [],
            "/api/v1/notifications/unread-count": 0,
            "/admin/auth/me": ADMIN,
            "/admin/dashboard/overview": {
                "userCount": 24, "jobCount": 3, "resumeCount": 19, "interviewCount": 30, "evaluationCount": 22,
                "interviewTrend": TREND, "scoreDistribution": SCORES,
            },
            "/admin/interviews": page([
                {"id": f"branch-{index}", "candidateName": USER["nickname"], "jobTitle": job["title"],
                 "status": 1 if index == 1 else 2, "createdAt": TIMESTAMP}
                for index, job in enumerate(JOBS, 1)
            ]),
        }
        return fixtures[path]

    def lineage_row(self, index):
        lineage, branch = f"lineage-{index}", f"branch-{index}"
        completed = branch in self.completed
        return {
            "lineageId": lineage, "rootSessionId": branch, "candidateName": USER["nickname"],
            "jobId": index, "jobTitle": job_for(lineage)["title"], "branchCount": 2,
            "activeBranchCount": 0 if completed else 1, "completedBranchCount": 2 if completed else 1,
            "bestCompletedScore": 86 if completed else None, "latestActivityAt": TIMESTAMP,
            "focusedBranchId": branch, "focusedBranchStage": "COMPLETED" if completed else "TECHNICAL_QNA",
            "focusedBranchStageDisplay": "已完成" if completed else "技术问答",
            "focusedBranchStatus": 2 if completed else 1, "focusedBranchProgress": 100 if completed else 60,
        }

    def branch_response(self, path, request):
        branch, action = path.split("/")[-2:]
        lineage = "lineage-" + branch.split("-")[1]
        if action == "turn-attempts" and isinstance(request, dict):
            self.completed.add(branch)
            return {
                "turnId": request.get("turnId"), "branchId": branch, "lineageId": lineage,
                "status": "COMPLETED", "candidateAnswer": request.get("candidateAnswer", ""),
            }
        if action != "transcript":
            raise KeyError(action)
        completed = branch in self.completed or branch.endswith("-alternative")
        messages = QUESTIONS if not completed else [
            *QUESTIONS, ("user", "我会先比较写入与查询的分位延迟，定位新增索引的维护开销，再按预设阈值决定是否回滚。"),
            ("ai", "面试已结束，可以查看评估报告。"),
        ]
        return {
            **branch_data(lineage, branch, completed), "jobId": job_for(lineage)["id"],
            "messages": [
                {"id": index, "owningBranchId": branch, "role": role, "messageType": "QUESTION" if role == "ai" else "ANSWER",
                 "content": content, "stage": "TECHNICAL_QNA", "sequence": index,
                 "expectsResponse": not completed and index == len(messages),
                 "deliveryStatus": "DELIVERED", "forkable": role == "ai", "createdAt": TIMESTAMP}
                for index, (role, content) in enumerate(messages, 1)
            ],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", choices=PREVIEWS)
    args = parser.parse_args()
    directory, port = PREVIEWS[args.app]
    if not (directory / "index.html").is_file():
        parser.error(f"请先构建前端：{directory}")

    def handler(*args, **kwargs):
        return PreviewHandler(*args, directory=directory, **kwargs)

    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"演示数据预览：http://127.0.0.1:{port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
