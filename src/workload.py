"""Synthetic workload generator for pipeline testing."""
import uuid
import json
import time
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Any, Optional
import xml.etree.ElementTree as ET


@dataclass
class Workload:
    """Represents a synthetic test workload."""
    workload_id: str
    workload_type: str  # 'http', 'file'
    created_at: str
    payload: Dict[str, Any]
    metadata: Dict[str, Any] = field(default_factory=dict)


class WorkloadGenerator:
    """Generates synthetic test workloads for pipeline validation."""

    def generate_http_workload(self, pipeline_name: str,
                                extra_data: Optional[Dict[str, Any]] = None) -> Workload:
        """Generate an HTTP-based synthetic workload."""
        workload_id = str(uuid.uuid4())
        payload = {
            "workload_id": workload_id,
            "pipeline_name": pipeline_name,
            "timestamp": datetime.utcnow().isoformat(),
            "type": "synthetic_validation",
            "data": {
                "test_value": f"test_{workload_id[:8]}",
                "created_at": time.time(),
            }
        }
        if extra_data:
            payload["data"].update(extra_data)

        return Workload(
            workload_id=workload_id,
            workload_type="http",
            created_at=datetime.utcnow().isoformat(),
            payload=payload,
            metadata={"pipeline_name": pipeline_name},
        )

    def generate_file_workload(self, pipeline_name: str,
                                target_dir: str,
                                filename_prefix: str = "workload",
                                file_format: str = "json") -> Workload:
        """Generate a file-based synthetic workload by creating a test file.

        Args:
            pipeline_name: Name of the pipeline
            target_dir: Directory where the file will be created
            filename_prefix: Prefix for the generated filename
            file_format: Format of the file ('json' or 'xml')

        Returns:
            Workload object with metadata about the generated file
        """
        workload_id = str(uuid.uuid4())
        target_path = Path(target_dir)
        target_path.mkdir(parents=True, exist_ok=True)

        file_extension = file_format.lower()
        if file_extension not in ["json", "xml"]:
            raise ValueError(f"Unsupported file format: {file_format}. Must be 'json' or 'xml'.")

        filename = f"{filename_prefix}_{workload_id[:8]}.{file_extension}"
        filepath = target_path / filename

        payload = {
            "workload_id": workload_id,
            "pipeline_name": pipeline_name,
            "timestamp": datetime.utcnow().isoformat(),
            "type": "synthetic_file_validation",
        }

        if file_extension == "json":
            filepath.write_text(json.dumps(payload, indent=2))
        elif file_extension == "xml":
            xml_content = self._dict_to_xml(payload)
            filepath.write_text(xml_content)

        return Workload(
            workload_id=workload_id,
            workload_type="file",
            created_at=datetime.utcnow().isoformat(),
            payload=payload,
            metadata={
                "pipeline_name": pipeline_name,
                "filepath": str(filepath),
                "filename": filename,
                "file_format": file_extension,
            },
        )

    def generate_json_data(self, schema: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Generate simple JSON test data.

        Args:
            schema: Optional dictionary to merge with base data

        Returns:
            Dictionary containing test data with unique identifier
        """
        base = {
            "id": str(uuid.uuid4()),
            "timestamp": datetime.utcnow().isoformat(),
            "type": "test",
        }
        if schema:
            base.update(schema)
        return base

    def generate_xml_data(self, schema: Optional[Dict[str, Any]] = None) -> str:
        """Generate simple XML test data.

        Args:
            schema: Optional dictionary to merge with base data

        Returns:
            XML string containing test data with unique identifier
        """
        base = {
            "id": str(uuid.uuid4()),
            "timestamp": datetime.utcnow().isoformat(),
            "type": "test",
        }
        if schema:
            base.update(schema)

        return self._dict_to_xml(base, root_name="test_data")

    def _dict_to_xml(self, data: Dict[str, Any], root_name: str = "workload") -> str:
        """Convert a dictionary to XML string.

        Args:
            data: Dictionary to convert
            root_name: Name of the root XML element

        Returns:
            Formatted XML string
        """
        root = ET.Element(root_name)
        self._build_xml_tree(root, data)

        # Pretty print the XML
        self._indent_xml(root)
        tree = ET.ElementTree(root)

        # Convert to string with XML declaration
        import io
        output = io.StringIO()
        tree.write(output, encoding='unicode', xml_declaration=True)
        return output.getvalue()

    def _build_xml_tree(self, parent: ET.Element, data: Any) -> None:
        """Recursively build XML tree from dictionary.

        Args:
            parent: Parent XML element
            data: Data to convert (dict, list, or primitive)
        """
        if isinstance(data, dict):
            for key, value in data.items():
                # Sanitize key to be valid XML element name
                safe_key = str(key).replace(" ", "_").replace("-", "_")
                child = ET.SubElement(parent, safe_key)

                if isinstance(value, (dict, list)):
                    self._build_xml_tree(child, value)
                else:
                    child.text = str(value)
        elif isinstance(data, list):
            for item in data:
                list_item = ET.SubElement(parent, "item")
                self._build_xml_tree(list_item, item)
        else:
            parent.text = str(data)

    def _indent_xml(self, elem: ET.Element, level: int = 0) -> None:
        """Add indentation to XML for pretty printing.

        Args:
            elem: XML element to indent
            level: Current indentation level
        """
        indent = "\n" + "  " * level
        if len(elem):
            if not elem.text or not elem.text.strip():
                elem.text = indent + "  "
            if not elem.tail or not elem.tail.strip():
                elem.tail = indent
            for child in elem:
                self._indent_xml(child, level + 1)
            if not child.tail or not child.tail.strip():
                child.tail = indent
        else:
            if level and (not elem.tail or not elem.tail.strip()):
                elem.tail = indent
