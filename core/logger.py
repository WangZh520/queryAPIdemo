"""运行日志：每个 doc 一个日志文件（logs/{doc_id}.log）+ stdout 镜像，含合规审计字段。

标准库 `logging` 实现，零新依赖、线程安全，供多线程 crawler 任意线程写入。
格式：`时间 级别 消息`，关键字段用 `k=v` 便于 grep。

合规事件统一以 `compliance=<kind>` 开头（见 `compliance()`），可用
`grep compliance= logs/xxx.log` 一键审计整个运行是否守住合规底线：
- config       启动时的监管参数（全局限速 / 域名退避 / robots / 观点开关）
- robots_skip  撞墙回头：robots.txt 禁止即跳过，绝不绕过
- backoff      撞墙回头：403/429/503 退避，尊重 Retry-After
- junk_drop    撞墙回头：登录墙/验证码/广告页整条丢弃，绝不绕过
- unsafe_url   安全边界：本机/内网/非 http(s) 的正文地址一律不抓
- domain_cap   单域名抓取达上限即停手，不把同一站点翻个底朝天
- slowdown     管理 AI 动态加限速（每个请求都不脱离监管）
- stance       观点只采有出处的公开言论
- summary      运行结束的合规汇总（grep 快速定位）
"""
import logging
import sys
from pathlib import Path

from config import ROOT, settings

_FORMAT = "%(asctime)s %(levelname)s %(message)s"


def _log_dir() -> Path:
    d = Path(settings.log.dir)
    if not d.is_absolute():
        d = ROOT / d
    return d


def log_path(doc_id: str) -> Path:
    """某次运行日志文件的绝对路径（供 UI 读取末尾几行）。"""
    return _log_dir() / f"{doc_id}.log"


class TailFileHandler(logging.Handler):
    """只保留日志文件末尾 `max_lines` 行的 FileHandler。

    追加写；行数超过 `max_lines + headroom` 时才裁剪到末尾 `max_lines` 行，
    避免每写一行都重写整个文件。`emit` 由 `logging.Handler.handle()` 的锁串行化，
    多线程安全。裁剪失败不影响主流程（下次超限再试）。
    """

    def __init__(self, path: Path, max_lines: int = 5000, encoding: str = "utf-8"):
        super().__init__()
        self.path = path
        self.max_lines = max(100, max_lines)
        self._headroom = max(100, self.max_lines // 10)
        self._encoding = encoding
        self._lines = self._count_lines()   # 续跑/复用已有文件时接续计数
        self._stream = self.path.open("a", encoding=self._encoding)

    def _count_lines(self) -> int:
        if not self.path.exists():
            return 0
        try:
            with self.path.open("r", encoding=self._encoding) as f:
                return sum(1 for _ in f)
        except OSError:
            return 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record) + "\n"
            self._stream.write(msg)
            self._stream.flush()
            self._lines += 1
            if self._lines > self.max_lines + self._headroom:
                self._trim()
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def _trim(self) -> None:
        try:
            self._stream.close()
            with self.path.open("r", encoding=self._encoding) as f:
                lines = f.readlines()
            keep = lines[-self.max_lines:]
            with self.path.open("w", encoding=self._encoding) as f:
                f.writelines(keep)
            self._lines = len(keep)
        except OSError:
            pass  # 裁剪失败不致命，下次超限再试
        finally:
            try:
                self._stream = self.path.open("a", encoding=self._encoding)
            except OSError:
                pass

    def close(self) -> None:
        try:
            if self._stream:
                self._stream.flush()
                self._stream.close()
        finally:
            super().close()


def get_run_logger(doc_id: str) -> logging.Logger:
    """返回某次运行（doc_id）的日志器；重复调用返回同一实例（幂等）。"""
    logger = logging.getLogger(f"run.{doc_id}")
    if logger.handlers:
        return logger

    level = getattr(logging, (settings.log.level or "INFO").upper(), logging.INFO)
    logger.setLevel(level)
    logger.propagate = False

    d = _log_dir()
    d.mkdir(parents=True, exist_ok=True)
    fh = TailFileHandler(d / f"{doc_id}.log", max_lines=settings.log.max_lines)
    fh.setFormatter(logging.Formatter(_FORMAT))
    logger.addHandler(fh)

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter(_FORMAT))
    logger.addHandler(sh)

    return logger


def compliance(logger: logging.Logger, kind: str, level: str = "info", **fields) -> None:
    """记录一条合规事件：统一 `compliance=<kind> k=v …` 格式，便于 grep 审计。"""
    msg = f"compliance={kind}"
    for k, v in fields.items():
        msg += f" {k}={v}"
    getattr(logger, level, logger.info)(msg)
