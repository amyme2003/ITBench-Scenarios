#!/usr/bin/env python3
"""
Transform investigation API response to proper JSON format for evaluation.

This script converts escaped JSON strings in the 'state' array to native JSON objects,
making it easier for LLM evaluation.

Usage:
    from transform_investigation_data import transform_investigation_json
    
    # Transform in-place
    transformed = transform_investigation_json(input_file, output_file)
    
    # Or use as standalone
    python transform_investigation_data.py input.json output.json
"""

import json
import sys
from pathlib import Path
from typing import Dict, Any, Optional


def transform_investigation_json(input_path: str, output_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Transform investigation output from escaped JSON strings to native objects.
    
    Args:
        input_path: Path to the input JSON file with escaped strings
        output_path: Optional path to save transformed JSON. If None, returns data only.
        
    Returns:
        Transformed data with native JSON objects
    """
    # Read input file
    with open(input_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    if "data" not in data or "state" not in data["data"]:
        raise ValueError("Invalid input format: missing 'data.state' field")
    
    state_array = data["data"]["state"]
    transformed_state = []
    
    # Parse each state item
    for idx, state_item in enumerate(state_array):
        if isinstance(state_item, str):
            try:
                # Parse the escaped JSON string
                parsed_item = json.loads(state_item)
                transformed_state.append(parsed_item)
            except json.JSONDecodeError as e:
                print(f"Warning: Failed to parse state item {idx}: {e}", file=sys.stderr)
                # Keep the original string if parsing fails
                transformed_state.append(state_item)
        else:
            # Already an object, keep as-is
            transformed_state.append(state_item)
    
    # Create the transformed output
    transformed = {
        "id": data.get("id"),
        "data": {
            "investigation_id": data["data"].get("investigation_id"),
            "state": transformed_state,
            "timestamp": data["data"].get("timestamp")
        }
    }
    
    # Save to output file if specified
    if output_path:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(transformed, f, indent=2, ensure_ascii=False)
        print(f"✓ Transformed data saved to: {output_path}")
    
    return transformed


def main():
    """Main execution function for standalone use."""
    if len(sys.argv) < 2:
        print("Usage: python transform_investigation_data.py <input_file> [output_file]")
        print("\nExample:")
        print("  python transform_investigation_data.py investigation.json investigation-transformed.json")
        sys.exit(1)
    
    input_file = Path(sys.argv[1])
    
    # Determine output file
    if len(sys.argv) >= 3:
        output_file = Path(sys.argv[2])
    else:
        # Default: add '-transformed' suffix
        output_file = input_file.parent / f"{input_file.stem}-transformed{input_file.suffix}"
    
    # Check if input file exists
    if not input_file.exists():
        print(f"Error: File not found: {input_file}", file=sys.stderr)
        sys.exit(1)
    
    # Transform the data
    print(f"Reading: {input_file}")
    try:
        transformed = transform_investigation_json(str(input_file), str(output_file))
        
        # Print statistics
        state_count = len(transformed["data"]["state"])
        print(f"✓ Transformation complete!")
        print(f"  Timeline steps: {state_count}")
        
        # Calculate size reduction
        input_size = input_file.stat().st_size
        output_size = output_file.stat().st_size
        reduction = ((input_size - output_size) / input_size) * 100 if input_size > 0 else 0
        print(f"  File size: {input_size:,} bytes → {output_size:,} bytes")
        print(f"  Change: {reduction:+.1f}%")
        
    except Exception as e:
        print(f"Error during transformation: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

# Made with Bob
