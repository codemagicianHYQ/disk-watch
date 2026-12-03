# 磁盘监控 Disk Watch

Windows **原生桌面软件**（CustomTkinter），**不依赖浏览器、不占用网页端口**。

实时记录文件创建/删除/修改，并用目录快照对比找出空间被谁吃掉。

## 已安装位置

- 程序：`D:\Tools\DiskWatch\DiskWatch.exe`
- 快捷方式：桌面 `磁盘监控.lnk`、`D:\Tools\磁盘监控.lnk`
- 自定义图标：深色圆角底板 + 青色硬盘扫描标识（非 Python 默认图标）

## 开发 / 重新打包

```bat
cd /d D:\Document\01programming\Python\disk-watch
build_exe.bat
安装到桌面.bat
```

源码运行：`python gui_main.py` 或双击 `open.vbs`。

## 功能

- 进程内实时监控（watchdog），无 Streamlit / 无网页端口
- 时段统计：净变化、新增、释放、Top 路径
- 快照对比、磁盘剩余趋势、监控根目录设置
