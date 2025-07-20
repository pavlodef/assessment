"""CLI tool for device compliance validation."""

import asyncio
import argparse
import json
import sys
from .validator import DeviceComplianceValidator, CheckStatus


async def validate_device(device_id: str, target_package: str, json_output: bool = False):
    """Run compliance validation on a device."""
    validator = DeviceComplianceValidator(device_id, target_package)
    
    if not json_output:
        print(f"Running compliance checks on device {device_id}...")
    
    result = await validator.validate()
    
    if json_output:
        output = {
            "device_id": result.device_id,
            "pass_overall": result.pass_overall,
            "checks": [
                {
                    "name": check.name,
                    "status": check.status.value,
                    "message": check.message,
                }
                for check in result.checks
            ],
        }
        print(json.dumps(output, indent=2))
    else:
        print(f"\n{'='*60}")
        print(f"Device: {result.device_id}")
        print(f"Overall: {'PASS' if result.pass_overall else 'FAIL'}")
        print(f"{'='*60}\n")
        
        for check in result.checks:
            status_symbol = {
                CheckStatus.PASS: "[PASS]",
                CheckStatus.FAIL: "[FAIL]",
                CheckStatus.WARN: "[WARN]",
            }[check.status]
            
            print(f"{status_symbol} {check.name:20s} - {check.message}")
        
        if result.failures:
            print(f"\n{len(result.failures)} failures:")
            for failure in result.failures:
                print(f"  - {failure.name}: {failure.message}")
        
        if result.warnings:
            print(f"\n{len(result.warnings)} warnings:")
            for warning in result.warnings:
                print(f"  - {warning.name}: {warning.message}")
    
    return 0 if result.pass_overall else 1


def main():
    parser = argparse.ArgumentParser(
        description="Validate Android device compliance for production rotation"
    )
    parser.add_argument("device_id", help="ADB device ID (e.g., IZZPGUCQJVSCLB5P)")
    parser.add_argument(
        "--package",
        default="com.zhiliaoapp.musically",
        help="Target package name (default: TikTok)",
    )
    parser.add_argument(
        "--json", action="store_true", help="Output results as JSON"
    )
    
    args = parser.parse_args()
    
    exit_code = asyncio.run(
        validate_device(args.device_id, args.package, args.json)
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
