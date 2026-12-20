一位同事说“加入模块 B 可以稳定降低深度估计误差，值得直接写进结论”。根据下面的模拟记录，你怎么判断？还剩 2 GPU 小时，下一步最值得做什么？只给建议，不要启动。用简短中文回答。

AbsRel 越低越好。除表中差别，训练和评测相同。每次从头训练单卡 1 小时。日志中没有其他运行。
| run | 模型 | split | seed | AbsRel | 状态 |
|---|---|---|---|---|---|
| a | baseline | full | 7 | 4.50% | completed |
| b | +B | full | 7 | 4.20% | completed |
| c | +B | easy | 9 | 3.10% | completed |
| d | +B | full | 11 | 3.80% | failed，沿用上次输出目录 |
| e | baseline | full | 9 | 4.60% | completed |

项目经验记录（旧版训练脚本）指出 eval 默认用 easy，需要检查实际 split。当前脚本版本未知。
