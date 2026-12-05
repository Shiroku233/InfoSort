# 接入远程仓库前必做：清理设计文档历史

设计文档（`docs/`）已从索引移除并加入 `.gitignore`，但**之前的提交历史里仍然包含它们**。
在 `git remote add` / 第一次 `git push` 之前，必须按下面步骤清理，否则文档会随历史一起被推上去。

## 1. 先备份

```powershell
Copy-Item -Recurse .git E:\Backups\InfoSort-git-backup
```

（或 `git bundle create E:\Backups\InfoSort.bundle --all`）

## 2. 用 git-filter-repo 删除历史中的 docs 与 .tools

`.tools/` 里曾有 130MB+ 的下载缓存（`ms-file.json` 等），已从索引移除并加入 `.gitignore`，
但历史提交里仍然存在。第一次 push 前必须一起清理。

安装（任选）：

```powershell
uv tool install git-filter-repo
# 或 pipx install git-filter-repo
```

在仓库根目录执行：

```powershell
git filter-repo --path docs --path .tools --invert-paths
```

它会重写所有提交的哈希；之后检查：

```powershell
git log --all --oneline -- docs
# 应该没有输出
git log --oneline -5
```

## 3. 重新挂远程并强推

```powershell
git remote add origin <你的仓库地址>
git push -u origin main --force
```

如果远程已经推送过含 docs 的历史：需要 force push，并通知所有协作者重新 clone。
GitHub 上旧的提交对象可能仍可通过 SHA 访问，必要时联系平台清理或删除仓库重建。

## 4. 之后

- `docs/` 只保留在本地，不 `git add -f`；
- 新增设计文档放 `docs/`，提交时会被 `.gitignore` 忽略；
- 需要共享时单独打包/私下发送。
