# 吞吐量紀錄（好奇用；只看時間與 usage）— 2026-12-01T09:54:47Z 期中
Spark 31B 測速（合成提示，每分鐘完成請求數）：並行1 4.1、2 5.9、4 5.5、8 8.0；單通 prefill 680 tok/s、decode 11.1 tok/s
{
 "gemma26b_api": {
  "ok_calls": 432,
  "span_min": 9.7,
  "calls_per_min": 44.64,
  "mean_call_s": 1.3,
  "prompt_tok_total": 1084371,
  "completion_tok_total": 62283,
  "agg_completion_tok_s": 107.3,
  "agg_prompt_tok_s": 1867.4,
  "server_prefill_tok_s_mean": null,
  "server_decode_tok_s_mean": null
 },
 "gemma31b_spark_np8_midrun": {
  "ok_calls": 197,
  "span_min": 36.4,
  "calls_per_min": 5.41,
  "mean_call_s": 74.5,
  "prompt_tok_total": 493745,
  "completion_tok_total": 23774,
  "agg_completion_tok_s": 10.9,
  "agg_prompt_tok_s": 226.2,
  "server_prefill_tok_s_mean": 325.0,
  "server_decode_tok_s_mean": 2.6
 }
}

## 2026-12-01T11:35:11Z 主批跑完
{
 "qwen9b_main_spark_np1(09:56-11:31, GPU shared with 31B until 11:06)": {
  "ok_calls": 403,
  "span_min": 94.5,
  "calls_per_min": 4.27,
  "mean_call_s": 8.1,
  "prompt_tok_total": 1022419,
  "completion_tok_total": 58490,
  "agg_completion_tok_s": 10.3,
  "agg_prompt_tok_s": 180.4,
  "server_prefill_tok_s_mean": 2081.8,
  "server_decode_tok_s_mean": 28.2
 },
 "gemma31b_r1_spark_np8(final; shared with 9B 09:35-11:05)": {
  "ok_calls": 406,
  "span_min": 106.9,
  "calls_per_min": 3.8,
  "mean_call_s": 104.2,
  "prompt_tok_total": 1019103,
  "completion_tok_total": 48810,
  "agg_completion_tok_s": 7.6,
  "agg_prompt_tok_s": 158.9,
  "server_prefill_tok_s_mean": 250.4,
  "server_decode_tok_s_mean": 2.2
 }
}

## 2026-12-01T12:30:49Z Qwen 27B 跑完
{
 "qwen27b_spark_np2(11:32-12:28, GPU alone)": {
  "ok_calls": 389,
  "span_min": 55.1,
  "calls_per_min": 7.07,
  "mean_call_s": 17.0,
  "prompt_tok_total": 985551,
  "completion_tok_total": 51869,
  "agg_completion_tok_s": 15.7,
  "agg_prompt_tok_s": 298.4,
  "server_prefill_tok_s_mean": 587.0,
  "server_decode_tok_s_mean": 10.5
 }
}

## 2026-12-01T13:46:08Z 31B r2 跑完
{
 "gemma31b_r2_spark_np2(12:31-13:41, GPU alone)": {
  "ok_calls": 425,
  "span_min": 71.1,
  "calls_per_min": 5.98,
  "mean_call_s": 20.0,
  "prompt_tok_total": 1069095,
  "completion_tok_total": 50666,
  "agg_completion_tok_s": 11.9,
  "agg_prompt_tok_s": 250.7,
  "server_prefill_tok_s_mean": 485.7,
  "server_decode_tok_s_mean": 8.2
 }
}
