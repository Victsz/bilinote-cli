# start back end
```
victor@Vic-Server:~/workspace/KIRO/BiliNote$ uv run --directory /home/victor/workspace/KIRO/BiliNote/backend main.py
```
# do generate
```
uv --directory /home/victor/workspace/KIRO/BiliNote/bilinote-cli/bilinote-cli run bilinote --backend-url http://localhost:8483 generate url https://www.bilibili.com/video/BV1VRgNz7EoN --model Pro/deepseek-ai/DeepSeek-V3 -o result.md --style business --extras "用批判的角度进行深度的评价, 以 ##批判 为结尾部分的标题"


uv --directory /home/victor/workspace/KIRO/BiliNote/bilinote-cli/bilinote-cli run bilinote --backend-url http://localhost:8483 generate url https://www.bilibili.com/video/BV1ZG411m75E?spm_id_from=333.1245.0.0 --model Pro/deepseek-ai/DeepSeek-R1 -o 调研能力.md --style business --extras "详细列出步骤和注意事项
提供每一步的 What How  Why 
附上建议和批判性的思考"


uv --directory /home/victor/workspace/KIRO/BiliNote/bilinote-cli/bilinote-cli run bilinote --backend-url http://localhost:8483 generate url https://www.bilibili.com/video/BV1xPgVzWETq --model Pro/deepseek-ai/DeepSeek-R1 -o 调研能力.md --style business --extras "详细列出步骤和注意事项
提供每一步的 What How  Why 
附上建议和批判性的思考"


uv --directory /home/victor/workspace/KIRO/BiliNote/bilinote-cli/bilinote-cli run bilinote --backend-url http://localhost:8483 generate url https://www.bilibili.com/video/BV1t9uizsEoR --model Pro/deepseek-ai/DeepSeek-R1 -o 稳定币底层商业逻辑_上篇.md --style business --extras "详细列出步骤和注意事项
提供每一步的 What How  Why 
附上建议和批判性的思考"

uv --directory /home/victor/workspace/KIRO/BiliNote/bilinote-cli/bilinote-cli run bilinote --backend-url http://localhost:8483 generate url https://www.bilibili.com/video/BV1gZtAzEE64 --model Pro/deepseek-ai/DeepSeek-R1 -o 充满不确定性的世界里思考.md --style business --extras "详细列出步骤和注意事项
提供每一步的 What How  Why 
附上建议和批判性的思考"



uv --directory /home/victor/workspace/KIRO/BiliNote/bilinote-cli/bilinote-cli run bilinote --backend-url http://localhost:8483 generate url https://www.bilibili.com/video/BV1Vk8CzBEXT --model Pro/deepseek-ai/DeepSeek-R1  --style business --extras "必须有一级标题
详细列出[观点] - [时间点|论据|逻辑|批判性思考]
提供必要的 What(观点) How - Why (逻辑) 
"

```
# reference
```
uv run bilinote --backend-url http://localhost:8483 provider add --interactive --name SF --type custom --api-key $SF_KEY --base-url $SF_URL
uv run bilinote --backend-url http://localhost:8483 provider list
# add to provider via ID only
uv run bilinote --backend-url http://localhost:8483 --verbose model add --provider 9465b6d4-f3c2-4e5e-b7df-5d8a6a9dd976 --name "zai-org/GLM-4.5" --display-name "SF_GLM-4.5"
```