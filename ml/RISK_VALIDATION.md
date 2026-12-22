# Risk score validation

Use a held-out collection of real PDF or DOCX contracts that you have permission to evaluate. Ask a reviewer with contract expertise to assign each agreement a Low, Medium, or High label using a documented rubric before seeing LegalBridge's results. Include examples at every level and keep the evaluation set separate from contracts used to tune the rules.

Copy `risk_validation_template.csv` to a private directory. Enter one document path and its expert label per row. Relative paths resolve from the CSV directory. Keep the contracts and manifest outside Git.

Run from the project root with its Python environment:

```powershell
..\venv\Scripts\python.exe -m ml.evaluate_risk path/to/private-manifest.csv
```

The script evaluates the overall level returned by the project's analysis engine and reports accuracy, per-class precision and recall, F1, sample counts, and a confusion matrix. Record the dataset size and review protocol with any published result. A sample run with synthetic data verifies the evaluation workflow only.
