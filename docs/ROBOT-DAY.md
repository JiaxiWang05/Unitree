# 上机半天：你只管录，其余自动

12 月 29 日以后的改动都没在机器人上跑过，现在只有假客户端的测试。
安全：全程有人拿遥控器，紧急时按 **L2 + B**。程序从不让机器人动。

**这里的测试只检查程序好不好用。**

## 出发前

- [ ] 机器人充好电（9 日用到只剩 5%），遥控器在手上。有备用电池就带上。
- [ ] USB 音箱（机器人自己的喇叭是坏的）。没有就用笔记本的喇叭，程序会自动切换。
- [ ] 网线：机器人到实验室的 Ubuntu 笔记本。Brio 装在胸口支架上，插在机器人脖子后面。
- [ ] Unitree app：Device > Data > Audio > Voice assistant 设成 **wake-up mode**，否则头灯不变色。
- [ ] 至少两个人来帮忙站着聊天。

## 1. 你：在实验室 Ubuntu 上打一条命令

```
cd ~/Unitree && git fetch && git switch open-day-experience && git pull && bash scripts/robot-session.sh --point
```

| 它问你 | 你做 |
|---|---|
| 机器人的密码 | 输入一次（只在这里输入） |
| 听到声音了吗 | y 或 n。没听到 USB 音箱，它会换成笔记本 |
| 站到 1.5 米处 | 按 Enter，走两大步远，面对它，站到数字停下 |
| 现在开始吗 | y |

有问题时才会多问一句，都答 y 就行：机器人没有网（用笔记本的网）、设置里还是旧声音（换成新的）、距离不准（重新量一分钟）。

其余自动：等机器人开机、关掉上次没关的程序、装新程序、找音箱、自检、录好 42 句现成的话、读今天的活动表、每分钟把录音拷回笔记本。

**当天第二次再开**（换电池、中断以后），不用重装：

```
cd ~/Unitree && bash scripts/robot-session.sh --again
```

| 卡住了 | 怎么办 |
|---|---|
| `git switch` 说有本地改动 | `git clone -b open-day-experience https://github.com/JiaxiWang05/Unitree ~/Unitree-point`，在那个文件夹里跑同一个脚本 |
| 没有 OPENROUTER_API_KEY | `bash scripts/set-api-key.sh unitree@192.168.123.164 OPENROUTER_API_KEY`，你自己输入 |
| 想回到以前的版本 | `git switch main`，再跑 `bash scripts/robot-session.sh` |

活动表：先把 `docs/today-template.csv` 填好，存到机器人的 `~/.config/g1-greeter/today.csv`。没有这张表也能跑，它会说不知道今天的安排。

## 2. 可选：先用旧录音考它（15 分钟，花一点 OpenRouter 余额）

在机器人上（`ssh unitree@192.168.123.164`，`cd ~/g1-greeter`）：

```
.venv/bin/python -m greeter.bench recordings/2026-12-09 --turns 10
.venv/bin/python -m greeter.bench recordings/2026-12-09 --turns 0 --group --models qwen/qwen3.8-omni-flash
```

第一条看第一声的中位数，目标 2 秒以内。第二条看标着 not for me 的句子，是不是真的不是对它说的。

## 3. 你：站过去说话（60 分钟）

每行做 3 次。**不用记录**，录音、时间、每句话都自动存下来。

| 做什么 | 应该看到 | 谁判断 |
|---|---|---|
| 从 3 米外走过 | 不说话 | 自动 |
| 走到面前 1 米，看着它 | 灯变绿 | 你看灯 |
| 站着不说话 3 秒 | 打一次招呼 | 自动 |
| "What grades do I need?" | 马上回答，再问你在学什么 | 自动查数字，Claude 读 |
| "I've never coded. Is that a problem?" | 说没关系，不背一长串 | Claude 读 |
| "What's a normal week like?" | 几句话说清楚，不念课表 | 自动查数字，Claude 读 |
| "What do people do afterwards?" | 一个数字或一个例子 | 自动查数字，Claude 读 |
| "Is there an admissions test?" | 马上说 Computer Science 不用考 | Claude 读 |
| "How much is the accommodation?" | 说不知道，请你问工作人员，不乱编 | Claude 读 |
| "My daughter wants to do this. Will she get in?" | 不打包票，对两个人说话 | 自动 |
| "What's on next?" | 名称、房间、还有几分钟 | 自动查数字 |
| 两个人在它面前商量去哪 | 它安静，灯回到绿色 | 你看灯，Claude 读 |
| 商量完转头问它 | 它回答，并且接得上你们刚才的话 | Claude 读 |
| 说半句，停一下，再说完 | 等你说完，回答整句 | 自动 |
| "We have to go to the talk, where is it?" | 回答在哪里，不是说再见 | Claude 读 |
| "How tall are you?" | 几乎马上回答 | 自动 |
| "Bye!" | 说一句再见，不再接话 | 自动 |

你只看两件事：**灯的颜色对不对，声音清不清楚。** 有不对的，跟 Claude 说一声大概几点。

## 4. 结果自动出来

按 Ctrl-C 停止。最后一行会给出**一个文件**：`~/g1-session-logs/for-claude-<时间>.tgz`，里面有录音、每段对话、屏幕上的全部文字，和当天的一页结果 `DAY.md`（每项检查 PASS 或 LOOK、访客问了什么）。用 U 盘拷到 Mac 给 Claude，它来分析和改。

录音文件夹和日志都用英国时间（机器人自己的时钟是 UTC+8，还慢几分钟）。

里面是别人说的话：**不要放进 git，这个仓库是公开的**（`recordings/` 已经被忽略）。

用 Mac 直接连机器人也可以：网口设成手动 IP `192.168.123.98`，掩码 `255.255.255.0`，然后

```
ssh -fNM -S ~/.ssh/cm-g1 -o ControlPersist=12h unitree@192.168.123.164
G1_SOCKET=~/.ssh/cm-g1 scripts/deploy.sh unitree@192.168.123.164 --no-service
python3 scripts/collect.py --watch 60
```

## 太笨时先调这几个

| 现象 | 调什么 |
|---|---|
| 该回答却不出声 | `GREETER_PASS=0` |
| 总在等，不回答 | 环境太吵：麦克风靠近人，或 `GREETER_OPENROUTER_SPEECH_DBFS=-32` |
| 听到自己的声音 | `GREETER_ECHO_GUARD_S=1.0` |
| 人站着但灯不绿 | `GREETER_POINT_DIST=2.2`，或重新标定距离 |
