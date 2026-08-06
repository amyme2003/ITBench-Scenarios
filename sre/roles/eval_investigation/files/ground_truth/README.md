# Ground Truth Extraction 
Aim: To extract fault condition and propagation chain form ground truth.
Refer ITBench-Scenarios repository [here](https://github.com/itbench-hub/ITBench-Scenarios/tree/main/sre/roles/scenarios/files) for ground truth files.
## Quick Summary

1. **Converted YAML to JSON** using `yq`:
   ```bash
   yq eval -o=json groundtruth_v1.yaml > groundtruth_v1.json
   ```

2. **Extracted fault condition** from `spec.fault[0]` 

3. **Extracted fault propagation chain** from `spec.propagations[]`

4. **Created** `scenario-id.json` with simplified structure

## Result

```json
{
  "scenario_id": "id",
  "fault_condition": { ... },
  "fault_propagation_chain": [ ... ]
}
```
