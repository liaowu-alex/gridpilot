# T-013 验证实现

- AC-1401 运行 [test_media_comparison.py](../../tests/test_media_comparison.py)。真实 Flask 请求配合独立的临时 SQLite，覆盖同源、缺件、替换轮次、工具或版本不同、跨组和歧义。[render.cjs](../../tests/render.cjs) 从两个相反入口核对参数顺序和文件归属。
- AC-1402 运行 `node --test tests/media_sync.cjs`，覆盖共同时钟、暂停定位、播放失败、漂移校正、缓冲和关闭。再以真实浏览器打开两段视频，核对位置和各自的播放时间。
- AC-1403 临时库验证单独复核及权限。实际本地测试区只切换、查看和清空本轮临时草稿，不提交结论。操作见[验收步骤](../acceptance/F-013.md)。
