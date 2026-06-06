# KubePredictiveScale

KubePredictiveScale is a predictive horizontal pod autoscaling system that combines LSTM-based time series forecasting with KEDA (Kubernetes Event-Driven Autoscaler) to scale Kubernetes pods based on predicted CPU usage. Instead of reacting to resource spikes after they happen, the system forecasts CPU demand one step ahead and triggers scaling decisions proactively.
The model uses a lookback window of 24 time steps (each step representing a 5-minute interval, covering 2 hours of history) to predict the next step, enabling the autoscaler to act before congestion occurs.

## Project Structure

    KubePredictiveScale/
    |-- carsesv/                        Kubernetes manifests for the car service demo app
    |   |-- carsesv_deployment.yaml
    |   |-- carsesv_serv.yaml
    |   |-- ns.yaml
    |-- k8s/                            Kubernetes manifests for the autoscaling infrastructure
    |   |-- calico.yaml                 Network policy
    |   |-- deployment.yaml             Predictor deployment
    |   |-- pushgateway.yaml            Prometheus Pushgateway
    |   |-- rbac.yaml                   Role-based access control
    |   |-- replayer_deployment.yaml    Replayer deployment
    |   |-- scaleobject.yaml            KEDA ScaledObject definition
    |-- model/                          Trained model artifacts
    |   |-- lstm_pod_cpu.pth            PyTorch LSTM model weights
    |   |-- model_config.json           Model hyperparameters and configuration
    |   |-- scaler.pkl                  MinMaxScaler fitted on training data
    |-- predictor/                      Predictor service
    |   |-- Dockerfile
    |   |-- predictor.py               Loads LSTM model, runs inference, pushes metric
    |   |-- requirements.txt
    |-- replayer/                       Replayer service
    |   |-- Dockerfile
    |   |-- replayer.py                Reads CSV data and sends CPU metrics to predictor
    |   |-- replayer_requirements.txt
    |   |-- data_host.csv              Historical CPU usage data used for replay
    |-- training/                       Model training notebooks
    |   |-- EDA_CPU_TimeSeries_5m.ipynb          Exploratory data analysis
    |   |-- Time_Series_FFT_VMScaleVMScale.ipynb  Frequency analysis
    |   |-- Train_LSTM.ipynb                      Model training script
    |-- README.md
    |-- .gitignore


## Requirements

    Kubernetes cluster (tested on v1.26+)
    kubectl configured to point at your cluster
    KEDA v2.x installed on the cluster
    Prometheus and Prometheus Pushgateway deployed
    Docker (to build and push images)
    Python 3.9+ (for local training or running notebooks)
    PyTorch 2.x
    Node: Git LFS is required if you want to track model files (*.pth, *.pkl)


## Quickstart

### 1. Clone the Repository

    git clone https://github.com/your-username/KubePredictiveScale.git
    cd KubePredictiveScale

### 2. (Optional) Pull Model Files with Git LFS

If model files are tracked with Git LFS:

    git lfs install
    git lfs pull

Otherwise, download the model files manually and place them under model/.

### 3. Build and Push Docker Images

Replace YOUR_REGISTRY with your Docker registry (e.g. Docker Hub username or private registry).

Build the predictor image:

    cd predictor
    docker build -t YOUR_REGISTRY/predictor:latest .
    docker push YOUR_REGISTRY/predictor:latest

Build the replayer image:

    cd ../replayer
    docker build -t YOUR_REGISTRY/replayer:latest .
    docker push YOUR_REGISTRY/replayer:latest

### 4. Update Image References in Manifests

Open k8s/deployment.yaml and k8s/replayer_deployment.yaml and replace the image field with your pushed image paths.

### 5. Apply Kubernetes Manifests

Create the namespace first:

    kubectl apply -f carsesv/ns.yaml

Apply networking and RBAC:

    kubectl apply -f k8s/calico.yaml
    kubectl apply -f k8s/rbac.yaml

Deploy Prometheus Pushgateway:

    kubectl apply -f k8s/pushgateway.yaml

Deploy the demo application (car service):

    kubectl apply -f carsesv/carsesv_deployment.yaml
    kubectl apply -f carsesv/carsesv_serv.yaml

Deploy the predictor and replayer:

    kubectl apply -f k8s/deployment.yaml
    kubectl apply -f k8s/replayer_deployment.yaml

Apply the KEDA ScaledObject:

    kubectl apply -f k8s/scaleobject.yaml

### 6. Verify Everything Is Running

    kubectl get pods -A
    kubectl get scaledobject -A

Check that the predictor is pushing metrics to Pushgateway. Open the Pushgateway dashboard in your browser (default port 9091) and confirm the predicted CPU metric appears.


## Model Details

Architecture: LSTM (Long Short-Term Memory)

Input: 24 time steps of normalized CPU usage (5-minute intervals, covering 2 hours)

Output: 1 predicted value (next 5-minute CPU usage)

Training data: Pod CPU usage time series collected from a Kubernetes cluster

Normalization: MinMaxScaler fitted on training data, saved as scaler.pkl

Framework: PyTorch

Hyperparameters are stored in model/model_config.json.

To retrain the model, open and run training/Train_LSTM.ipynb. Make sure to save the new .pth and .pkl files back to the model/ directory and rebuild the predictor Docker image.


## Configuration

KEDA scaling behavior is defined in k8s/scaleobject.yaml. Key fields to adjust:

    minReplicaCount      Minimum number of pod replicas (default: 1)
    maxReplicaCount      Maximum number of pod replicas (default: 10)
    threshold            CPU metric threshold that triggers scaling
    pollingInterval      How often KEDA polls the metric (seconds)

The predictor reads model paths and Pushgateway address from environment variables defined in k8s/deployment.yaml.
## License

This project was developed as a graduation thesis. All rights reserved by the author.