# 工作库备份与恢复演练

升级或移动工作台前，可以用随包脚本从运行中的 SQLite 创建一致快照。快照包含当时已提交的教材、题库、换版报告、冻结试卷及本地作答记录。默认数据库路径与工作台一致。如启动时用 `--db` 或 `QUESTION_STUDIO_DB` 另设了路径，备份时通过 `--db` 传入同一路径。

进入工程目录，在用户私有且支持硬链接的本地磁盘选择一个已建立的备份目录。下面把 `backups` 用作示例。

```bash
mkdir -p backups
python3 -B tools/workspace_snapshot.py backup backups/question-studio.zip
python3 -B tools/workspace_snapshot.py verify backups/question-studio.zip
python3 -B tools/workspace_snapshot.py restore backups/question-studio.zip --output backups/restored-question-studio.sqlite3
python3 -B main.py --db backups/restored-question-studio.sqlite3 --port 18177
```

打开备用工作台的 [换版报告](http://127.0.0.1:18177/#revisions)，并抽查冻结卷、题库和作答记录。恢复命令只写新文件。如果目标文件已存在，或目标名存在 WAL、SHM、journal 附件，命令退出并保留原文件。

备份使用 SQLite 在线快照，包含已写入 WAL 的提交。验证读取项目标识、大小和 SHA-256，再运行 SQLite 完整性和外键检查。恢复完成后才以排他方式发布成文件。校验失败会清理临时文件。摘要用于发现意外损坏，备份应从可信位置取得。ZIP 含完整业务数据，请按工作库同等权限保存。迁移仍在使用的考生入口时，应同时保留可访问的正确服务地址和已发放的作答凭据。 [SQLite 在线备份接口](https://www.sqlite.org/backup.html) · [SQLite 完整性检查](https://www.sqlite.org/pragma.html#pragma_integrity_check)

## 保留现场试用工作库

日常库和试用库可分别备份。若要保留试用中的印发或交班登记，请在本项目目录执行以下命令。先确保 `backups` 目录存在，使用新的备份文件名。验收页的浏览器观察记录可以从该页另外导出 JSON。

```sh
python3 -B tools/workspace_snapshot.py backup backups/field-trial.zip --db runtime/field-trial/workspace.sqlite3
python3 -B tools/workspace_snapshot.py verify backups/field-trial.zip
```
