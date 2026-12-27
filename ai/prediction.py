import math


def predict_anomalies(feature_frame, artifact):
    if feature_frame.empty:
        return []
    if artifact is None:
        raise ValueError("The Isolation Forest model has not been trained.")

    pipeline = artifact["pipeline"]
    feature_columns = artifact["feature_columns"]
    features = feature_frame[feature_columns]
    predictions = pipeline.predict(features)
    decision_scores = pipeline.decision_function(features)
    results = []
    for row, prediction, score in zip(
        feature_frame.to_dict(orient="records"),
        predictions,
        decision_scores,
    ):
        risk_score = 1.0 / (1.0 + math.exp(max(-60.0, min(60.0, 8.0 * score))))
        event_id = int(row.get("record_id", row.get("window_id")))
        risk_level = (
            "HIGH" if risk_score >= 0.75
            else "MEDIUM" if risk_score >= 0.55
            else "LOW"
        )
        results.append(
            {
                "event_id": event_id,
                "record_id": event_id if "record_id" in row else None,
                "is_anomaly": int(prediction) == -1,
                "risk_score": round(float(risk_score), 4),
                "risk_level": risk_level,
                "decision_score": round(float(score), 6),
                "features": {
                    name: (
                        float(row[name])
                        if row[name] is not None
                        else None
                    )
                    for name in feature_columns
                },
            }
        )
    return results
