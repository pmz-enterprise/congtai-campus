# 视频局部重建审计

逐段视频证据与真实局部点云。坐标、比例和方向各自独立，尚未拼接成已核准的校园模型。旧校园草图的楼位、道路与绿化仍待重建。

统计：5 个视频，185 个切段；94 段产生局部点云（其中 24 段覆盖不完整），16 段失败，0 段待完成。

| 视频段 | 时间 | 状态 | 注册帧 | 点数 | 中位误差 / px | 中位视差 / ° |
|---|---|---|---:|---:|---:|---:|
| aerial-001 | 00:00.0–00:04.7 | not_attempted | 0/— | — | — | — |
| aerial-002 | 00:04.7–00:05.1 | not_attempted | 0/— | — | — | — |
| aerial-003 | 00:05.3–00:11.4 | reconstructed | 37/37 | 4093 | 0.631 | 7.11 |
| aerial-004 | 00:11.8–00:16.7 | degenerate_model | 0/29 | — | — | — |
| aerial-005 | 00:17.0–00:22.0 | reconstructed | 29/29 | 8055 | 0.365 | 4.91 |
| aerial-006 | 00:22.4–00:27.4 | reconstructed | 30/30 | 8995 | 1.099 | 4.21 |
| aerial-007 | 00:27.7–00:37.1 | reconstructed | 57/57 | 21924 | 0.940 | 6.71 |
| aerial-008 | 00:37.4–00:48.7 | reconstructed | 69/69 | 33087 | 0.515 | 5.95 |
| aerial-009 | 00:49.0–00:55.6 | reconstructed | 39/39 | 19175 | 0.498 | 6.37 |
| aerial-010 | 00:56.0–00:59.5 | no_model | 0/20 | — | — | — |
| aerial-011 | 00:59.8–01:06.8 | reconstructed | 42/42 | 25636 | 0.593 | 5.32 |
| aerial-012 | 01:07.1–01:10.1 | reconstructed | 17/17 | 5449 | 0.516 | 3.10 |
| aerial-013 | 01:10.4–01:15.4 | reconstructed | 30/30 | 9018 | 0.439 | 4.66 |
| aerial-014 | 01:15.7–01:23.4 | reconstructed | 46/46 | 25158 | 0.415 | 9.00 |
| aerial-015 | 01:23.7–01:31.4 | reconstructed | 46/46 | 20989 | 0.549 | 5.73 |
| aerial-016 | 01:31.8–01:42.1 | reconstructed | 63/63 | 11734 | 0.574 | 6.68 |
| aerial-017 | 01:42.4–01:52.8 | reconstructed | 63/63 | 13220 | 0.464 | 6.90 |
| aerial-018 | 01:53.1–02:03.4 | reconstructed | 37/63 | 13629 | 0.735 | 8.71 |
| aerial-019 | 02:03.8–02:24.7 | reconstructed | 64/64 | 34781 | 0.407 | 7.38 |
| aerial-020 | 02:25.0–02:35.4 | reconstructed | 63/63 | 21490 | 0.506 | 7.10 |
| aerial-021 | 02:35.7–02:46.1 | reconstructed | 63/63 | 15535 | 0.566 | 7.52 |
| aerial-022 | 02:46.4–03:01.6 | reconstructed | 32/47 | 28515 | 1.130 | 6.96 |
| aerial-023 | 03:01.8–03:02.6 | not_attempted | 0/— | — | — | — |
| aerial-024 | 03:02.6–03:14.2 | not_attempted | 0/— | — | — | — |
| immersive-001 | 00:00.0–00:20.2 | degenerate_model | 0/60 | — | — | — |
| immersive-002 | 00:20.3–00:36.0 | reconstructed | 46/46 | 4195 | 0.608 | 4.34 |
| immersive-003 | 00:36.0–01:04.0 | degenerate_model | 2/83 | 3816 | 0.196 | 6.21 |
| immersive-004 | 00:58.0–01:25.0 | reconstructed | 80/80 | 41773 | 0.513 | 5.25 |
| immersive-005 | 01:19.0–01:36.5 | reconstructed | 52/52 | 26842 | 0.542 | 5.06 |
| immersive-006 | 01:36.6–02:04.0 | reconstructed | 81/81 | 25315 | 0.614 | 4.73 |
| immersive-007 | 01:58.0–02:26.0 | reconstructed | 83/83 | 33469 | 0.553 | 4.76 |
| immersive-008 | 02:20.0–02:48.0 | reconstructed | 83/83 | 26404 | 0.692 | 4.24 |
| immersive-009 | 02:42.0–03:10.0 | reconstructed | 83/83 | 18430 | 0.787 | 4.07 |
| immersive-010 | 03:04.0–03:32.0 | reconstructed | 34/83 | 12551 | 0.725 | 4.40 |
| immersive-011 | 03:26.0–03:54.0 | reconstructed | 38/83 | 5523 | 0.902 | 5.62 |
| immersive-012 | 03:48.0–04:16.0 | reconstructed | 24/83 | 4135 | 0.685 | 9.06 |
| immersive-013 | 04:10.0–04:38.0 | reconstructed | 44/83 | 6946 | 0.768 | 4.94 |
| immersive-014 | 04:32.0–05:00.0 | reconstructed | 83/83 | 46381 | 0.583 | 5.40 |
| immersive-015 | 04:54.0–05:13.0 | reconstructed | 56/56 | 26302 | 0.657 | 4.73 |
| immersive-016 | 05:13.0–05:41.0 | reconstructed | 39/83 | 12752 | 0.589 | 4.84 |
| immersive-017 | 05:35.0–06:03.0 | reconstructed | 71/83 | 23180 | 0.680 | 4.64 |
| immersive-018 | 05:57.0–06:25.0 | reconstructed | 83/83 | 23230 | 0.603 | 5.33 |
| immersive-019 | 06:19.0–06:47.0 | reconstructed | 83/83 | 29721 | 0.655 | 5.19 |
| immersive-020 | 06:41.0–07:09.0 | reconstructed | 16/83 | 7612 | 0.567 | 4.55 |
| immersive-021 | 07:03.0–07:31.0 | reconstructed | 70/83 | 20340 | 0.776 | 4.27 |
| immersive-022 | 07:25.0–07:53.0 | reconstructed | 83/83 | 34498 | 0.622 | 4.49 |
| immersive-023 | 07:47.0–08:15.0 | reconstructed | 78/83 | 34083 | 0.598 | 6.29 |
| immersive-024 | 08:09.0–08:37.0 | reconstructed | 63/83 | 20049 | 0.642 | 5.68 |
| immersive-025 | 08:31.0–08:59.0 | reconstructed | 47/83 | 3297 | 0.934 | 3.90 |
| immersive-026 | 08:53.0–09:21.0 | degenerate_model | 0/83 | — | — | — |
| immersive-027 | 09:15.0–09:27.2 | reconstructed | 23/36 | 10027 | 0.353 | 11.01 |
| immersive-028 | 09:27.3–09:42.8 | reconstructed | 13/45 | 3065 | 0.451 | 8.59 |
| immersive-029 | 09:42.9–10:07.0 | degenerate_model | 0/71 | — | — | — |
| immersive-030 | 10:01.0–10:23.0 | degenerate_model | 0/65 | — | — | — |
| portrait-001 | 00:00.2–00:11.0 | reconstructed | 45/60 | 899 | 0.908 | 4.00 |
| portrait-002 | 00:09.0–00:22.1 | reconstructed | 15/37 | 6230 | 0.604 | 4.33 |
| portrait-003 | 00:22.4–00:23.4 | not_attempted | 0/— | — | — | — |
| portrait-004 | 00:23.4–00:26.2 | not_attempted | 0/— | — | — | — |
| portrait-005 | 00:26.2–00:27.3 | not_attempted | 0/— | — | — | — |
| portrait-006 | 00:27.3–00:29.4 | not_attempted | 0/— | — | — | — |
| portrait-007 | 00:29.4–00:30.4 | not_attempted | 0/— | — | — | — |
| portrait-008 | 00:30.4–00:34.4 | not_attempted | 0/— | — | — | — |
| portrait-009 | 00:34.4–00:35.5 | not_attempted | 0/— | — | — | — |
| portrait-010 | 00:35.5–00:39.3 | not_attempted | 0/— | — | — | — |
| portrait-011 | 00:39.3–00:40.3 | not_attempted | 0/— | — | — | — |
| portrait-012 | 00:40.3–00:42.5 | not_attempted | 0/— | — | — | — |
| portrait-013 | 00:42.5–00:43.5 | not_attempted | 0/— | — | — | — |
| portrait-014 | 00:43.5–00:47.3 | not_attempted | 0/— | — | — | — |
| portrait-015 | 00:47.3–00:48.3 | not_attempted | 0/— | — | — | — |
| portrait-016 | 00:48.5–00:58.9 | reconstructed | 27/58 | 402 | 0.653 | 20.75 |
| portrait-017 | 00:59.0–01:00.0 | not_attempted | 0/— | — | — | — |
| portrait-018 | 01:00.0–01:04.7 | not_attempted | 0/— | — | — | — |
| portrait-019 | 01:04.7–01:05.7 | not_attempted | 0/— | — | — | — |
| portrait-020 | 01:05.7–01:11.6 | not_attempted | 0/— | — | — | — |
| portrait-021 | 01:11.6–01:12.6 | not_attempted | 0/— | — | — | — |
| portrait-022 | 01:12.6–01:14.8 | not_attempted | 0/— | — | — | — |
| portrait-023 | 01:14.8–01:15.8 | not_attempted | 0/— | — | — | — |
| portrait-024 | 01:15.8–01:18.3 | not_attempted | 0/— | — | — | — |
| portrait-025 | 01:18.3–01:19.3 | not_attempted | 0/— | — | — | — |
| portrait-026 | 01:19.3–01:21.7 | not_attempted | 0/— | — | — | — |
| portrait-027 | 01:21.7–01:22.7 | not_attempted | 0/— | — | — | — |
| portrait-028 | 01:22.7–01:25.7 | not_attempted | 0/— | — | — | — |
| portrait-029 | 01:25.7–01:26.3 | not_attempted | 0/— | — | — | — |
| portrait-030 | 01:26.3–01:27.3 | not_attempted | 0/— | — | — | — |
| portrait-031 | 01:27.3–01:28.4 | not_attempted | 0/— | — | — | — |
| portrait-032 | 01:28.4–01:29.3 | not_attempted | 0/— | — | — | — |
| portrait-033 | 01:29.3–01:30.4 | not_attempted | 0/— | — | — | — |
| portrait-034 | 01:30.4–01:31.3 | not_attempted | 0/— | — | — | — |
| portrait-035 | 01:31.3–01:32.3 | not_attempted | 0/— | — | — | — |
| portrait-036 | 01:32.3–01:33.3 | not_attempted | 0/— | — | — | — |
| portrait-037 | 01:33.3–01:34.4 | not_attempted | 0/— | — | — | — |
| portrait-038 | 01:34.4–01:36.4 | not_attempted | 0/— | — | — | — |
| portrait-039 | 01:36.4–01:36.4 | not_attempted | 0/— | — | — | — |
| running-001 | 00:00.0–00:03.3 | not_attempted | 0/— | — | — | — |
| running-002 | 00:03.3–00:04.2 | not_attempted | 0/— | — | — | — |
| running-003 | 00:04.2–00:07.1 | not_attempted | 0/— | — | — | — |
| running-004 | 00:07.1–00:09.7 | not_attempted | 0/— | — | — | — |
| running-005 | 00:09.7–00:13.2 | not_attempted | 0/— | — | — | — |
| running-006 | 00:13.2–00:18.2 | not_attempted | 0/— | — | — | — |
| running-007 | 00:18.2–00:19.0 | not_attempted | 0/— | — | — | — |
| running-008 | 00:19.2–00:49.2 | degenerate_model | 0/89 | — | — | — |
| running-009 | 00:44.2–01:14.2 | reconstructed | 89/89 | 10660 | 0.759 | 6.40 |
| running-010 | 01:09.2–01:39.2 | no_model | 0/89 | — | — | — |
| running-011 | 01:34.2–02:04.2 | reconstructed | 77/89 | 11932 | 0.649 | 4.57 |
| running-012 | 01:59.2–02:29.2 | degenerate_model | 0/89 | — | — | — |
| running-013 | 02:24.2–02:54.2 | reconstructed | 89/89 | 13617 | 0.766 | 6.73 |
| running-014 | 02:49.2–03:19.2 | reconstructed | 89/89 | 15179 | 0.815 | 6.76 |
| running-015 | 03:14.2–03:44.2 | reconstructed | 78/89 | 12196 | 0.801 | 4.50 |
| running-016 | 03:39.2–04:09.2 | reconstructed | 89/89 | 6564 | 0.764 | 4.30 |
| running-017 | 04:04.2–04:34.2 | reconstructed | 8/89 | 2012 | 0.338 | 37.24 |
| running-018 | 04:29.2–04:59.2 | reconstructed | 17/89 | 187 | 0.643 | 14.52 |
| running-019 | 04:54.2–05:24.2 | reconstructed | 60/89 | 7121 | 0.943 | 6.54 |
| running-020 | 05:19.2–05:49.2 | reconstructed | 72/89 | 1678 | 0.868 | 1.86 |
| running-021 | 05:44.2–06:14.2 | reconstructed | 89/89 | 14271 | 0.592 | 7.99 |
| running-022 | 06:09.2–06:39.2 | reconstructed | 54/89 | 13103 | 0.877 | 4.79 |
| running-023 | 06:34.2–07:04.2 | degenerate_model | 0/89 | — | — | — |
| running-024 | 06:59.2–07:29.2 | reconstructed | 89/89 | 22507 | 0.901 | 4.64 |
| running-025 | 07:24.2–07:54.2 | reconstructed | 89/89 | 19526 | 0.823 | 6.24 |
| running-026 | 07:49.2–08:19.2 | reconstructed | 89/89 | 27635 | 0.626 | 7.23 |
| running-027 | 08:05.0–08:25.0 | reconstructed | 59/59 | 31417 | 0.649 | 8.09 |
| running-028 | 08:25.0–08:27.0 | not_attempted | 0/— | — | — | — |
| running-029 | 08:27.0–08:35.5 | not_attempted | 0/— | — | — | — |
| visit-001 | 00:00.0–00:04.7 | not_attempted | 0/— | — | — | — |
| visit-002 | 00:04.7–00:05.1 | not_attempted | 0/— | — | — | — |
| visit-003 | 00:05.1–00:13.7 | not_attempted | 0/— | — | — | — |
| visit-004 | 00:27.5–00:47.8 | reconstructed | 62/63 | 21576 | 0.397 | 5.87 |
| visit-005 | 00:48.2–00:58.8 | reconstructed | 52/64 | 15593 | 0.443 | 4.60 |
| visit-006 | 00:59.0–00:59.8 | not_attempted | 0/— | — | — | — |
| visit-007 | 00:60.0–01:19.0 | reconstructed | 57/59 | 2331 | 1.025 | 9.71 |
| visit-008 | 01:19.2–01:19.4 | not_attempted | 0/— | — | — | — |
| visit-009 | 01:19.4–01:24.4 | not_attempted | 0/— | — | — | — |
| visit-010 | 01:24.4–01:25.9 | not_attempted | 0/— | — | — | — |
| visit-011 | 01:26.1–01:43.4 | reconstructed | 26/53 | 1536 | 1.014 | 11.98 |
| visit-012 | 01:43.8–02:05.3 | reconstructed | 67/67 | 25221 | 0.401 | 6.90 |
| visit-013 | 02:05.7–02:12.9 | degenerate_model | 0/43 | — | — | — |
| visit-014 | 02:13.3–02:18.0 | reconstructed | 28/28 | 7667 | 0.410 | 4.17 |
| visit-015 | 02:18.4–02:40.4 | reconstructed | 67/67 | 33954 | 0.391 | 6.50 |
| visit-016 | 02:38.4–03:00.4 | reconstructed | 68/68 | 32928 | 0.415 | 6.12 |
| visit-017 | 02:58.4–03:20.4 | reconstructed | 67/67 | 32796 | 0.487 | 5.12 |
| visit-018 | 03:18.4–03:28.7 | reconstructed | 62/62 | 25792 | 0.413 | 4.62 |
| visit-019 | 03:29.1–03:38.8 | reconstructed | 59/59 | 15604 | 0.444 | 3.97 |
| visit-020 | 03:39.2–04:01.2 | reconstructed | 68/68 | 37158 | 0.374 | 7.29 |
| visit-021 | 03:59.2–04:03.8 | reconstructed | 27/27 | 14026 | 1.100 | 6.82 |
| visit-022 | 04:04.2–04:10.0 | reconstructed | 6/35 | 911 | 0.767 | 44.49 |
| visit-023 | 04:10.4–04:20.5 | reconstructed | 62/62 | 21720 | 0.437 | 5.56 |
| visit-024 | 04:20.9–04:34.8 | reconstructed | 43/43 | 18141 | 0.554 | 4.53 |
| visit-025 | 04:35.0–04:36.8 | not_attempted | 0/— | — | — | — |
| visit-026 | 04:36.8–04:40.1 | not_attempted | 0/— | — | — | — |
| visit-027 | 04:40.3–05:02.3 | reconstructed | 49/68 | 25336 | 0.390 | 7.53 |
| visit-028 | 05:00.3–05:22.3 | reconstructed | 68/68 | 29558 | 0.373 | 6.04 |
| visit-029 | 05:20.3–05:37.2 | reconstructed | 52/52 | 13169 | 0.745 | 4.49 |
| visit-030 | 05:37.6–05:41.2 | degenerate_model | 0/21 | — | — | — |
| visit-031 | 05:41.6–05:46.8 | reconstructed | 28/31 | 3084 | 1.130 | 4.81 |
| visit-032 | 05:47.2–06:09.2 | reconstructed | 68/68 | 16110 | 1.024 | 6.33 |
| visit-033 | 06:07.2–06:13.6 | reconstructed | 38/38 | 9280 | 0.596 | 5.25 |
| visit-034 | 06:14.0–06:22.8 | reconstructed | 8/53 | 4796 | 0.848 | 9.19 |
| visit-035 | 06:23.2–06:44.0 | reconstructed | 65/65 | 22272 | 0.913 | 8.38 |
| visit-036 | 06:44.4–06:54.4 | reconstructed | 61/61 | 11640 | 0.455 | 6.66 |
| visit-037 | 06:54.8–07:10.3 | reconstructed | 48/48 | 8378 | 0.903 | 6.37 |
| visit-038 | 07:10.7–07:29.8 | reconstructed | 59/59 | 24388 | 0.414 | 6.82 |
| visit-039 | 07:30.0–07:31.0 | not_attempted | 0/— | — | — | — |
| visit-040 | 07:31.2–07:50.0 | reconstructed | 53/58 | 7608 | 0.532 | 3.31 |
| visit-041 | 07:50.4–08:09.0 | reconstructed | 17/57 | 3024 | 0.347 | 6.92 |
| visit-042 | 08:09.4–08:16.2 | reconstructed | 18/41 | 1605 | 0.646 | 12.26 |
| visit-043 | 08:16.6–08:18.3 | degenerate_model | 0/9 | — | — | — |
| visit-044 | 08:18.7–08:20.5 | degenerate_model | 0/10 | — | — | — |
| visit-045 | 08:20.9–08:27.4 | degenerate_model | 0/39 | — | — | — |
| visit-046 | 08:27.8–08:41.6 | reconstructed | 42/42 | 24513 | 1.140 | 6.87 |
| visit-047 | 08:41.8–08:44.2 | not_attempted | 0/— | — | — | — |
| visit-048 | 08:44.2–08:47.5 | not_attempted | 0/— | — | — | — |
| visit-049 | 08:47.5–08:53.4 | not_attempted | 0/— | — | — | — |
| visit-050 | 08:53.4–08:55.5 | not_attempted | 0/— | — | — | — |
| visit-051 | 08:55.7–08:58.7 | reconstructed | 18/18 | 1139 | 1.008 | 1.96 |
| visit-052 | 08:58.9–09:01.4 | not_attempted | 0/— | — | — | — |
| visit-053 | 09:01.4–09:06.0 | not_attempted | 0/— | — | — | — |
| visit-054 | 09:06.0–09:21.0 | not_attempted | 0/— | — | — | — |
| visit-055 | 09:21.0–09:22.8 | not_attempted | 0/— | — | — | — |
| visit-056 | 09:22.8–09:35.8 | not_attempted | 0/— | — | — | — |
| visit-057 | 09:35.8–09:37.4 | not_attempted | 0/— | — | — | — |
| visit-058 | 09:37.4–09:47.2 | not_attempted | 0/— | — | — | — |
| visit-059 | 09:47.2–09:48.8 | not_attempted | 0/— | — | — | — |
| visit-060 | 09:48.8–09:54.5 | not_attempted | 0/— | — | — | — |
| visit-061 | 09:54.5–10:08.6 | not_attempted | 0/— | — | — | — |
| visit-062 | 10:08.6–10:09.9 | not_attempted | 0/— | — | — | — |
| visit-063 | 10:09.9–10:21.5 | not_attempted | 0/— | — | — | — |

注册率、像素误差与局部视差用于识别问题，不能证明全校建筑位置正确。镜头剪辑的先后顺序也不是空间邻接证据。

保留内容：每段独立数据库、原视频帧号、匹配、COLMAP 相机与稀疏点云、失败日志；无可靠基线的镜头不生成替代楼体。

## 独立局部联合与受控重试

各组独立任意尺度。可靠点子集与原始点数分开记录；联合注册不表示楼体或道路完整。

| 局部组 | 类型 | 注册帧 | 默认点数 | 原始点数 | 质量 |
|---|---|---:|---:|---:|---|
| aerial-campus-coarse | joint-sfm | 74 | 12414 | 35663 | review_required |
| aerial-lizhi | joint-sfm | 37 | 39667 | — | locally_usable |
| immersive-004005-joint | joint-sfm | 115 | 17753 | 59373 | locally_usable |
| running-014015-joint | joint-sfm | 84 | 2772 | 12123 | fragmentary_review_required |
| component-01 | aligned-component | 115 | 20266 | 68615 | verified_local_links_only |
| component-02 | aligned-component | 213 | 22607 | 85188 | verified_local_links_only |
| component-03 | aligned-component | 122 | 22907 | 72683 | verified_local_links_only |
| component-04 | aligned-component | 149 | 15003 | 52951 | verified_local_links_only |
| component-05 | aligned-component | 197 | 24759 | 88921 | verified_local_links_only |
| component-06 | aligned-component | 115 | 13785 | 42727 | verified_local_links_only |
| immersive-003-refined-0 | refined-component | 83 | 31622 | — | locally_usable |
| immersive-010-refined-0 | refined-component | 34 | 8397 | — | locally_usable_partial_surface |
| immersive-010-refined-1 | refined-component | 26 | 4426 | — | locally_usable_partial_surface |
| immersive-011-refined-0 | refined-component | 35 | 3420 | — | locally_usable_partial_surface |
| immersive-011-refined-1 | refined-component | 31 | 8224 | — | locally_usable_partial_surface |
| immersive-012-refined-0 | refined-component | 18 | 1834 | — | locally_usable_stair_patch |
| immersive-012-refined-1 | refined-component | 19 | 1557 | — | locally_usable_stair_patch |
| immersive-012-refined-2 | refined-component | 6 | 392 | — | small_surface_patch_only |
| immersive-020-refined-0 | refined-component | 16 | 5835 | — | locally_usable_partial_surface |
| immersive-020-refined-1 | refined-component | 54 | 5156 | — | locally_usable_partial_surface |
| immersive-020-refined-2 | refined-component | 8 | 668 | — | small_surface_patch_only |
| immersive-028-refined-1 | refined-component | 14 | 1002 | — | foreground_dominated_not_usable_for_courtyard_layout |
| immersive-028-refined-2 | refined-component | 36 | 1206 | — | foreground_dominated_not_usable_for_courtyard_layout |

可下载的观察表面：

- aerial-009：1658216 顶点，2802975 三角形。白屋面轨迹仅用于刚性显示旋正；不做封闭填洞，不代表米制或校园定位。
- 励志楼 · 两个航拍视角联合重建：772396 顶点，1267866 三角形。白屋面轨迹仅用于刚性显示旋正；不做封闭填洞，不代表米制或校园定位。