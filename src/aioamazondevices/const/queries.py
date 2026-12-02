# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""GraphQL queries for Amazon devices."""

QUERY_DEVICE_DATA = """
query getDevicesBaseData {
  listEndpoints(
    listEndpointsInput: {
      includeHouseholdDevices: true
    }
  ) {
    ...DeviceEndpoints
  }
}

fragment DeviceEndpoints on ListEndpointsResponse {
  endpoints {
    endpointId: id
    friendlyNameObject { value { text } }
    manufacturer { value { text } }
    model { value { text } }
    serialNumber { value { text } }
    softwareVersion { value { text } }
    creationTime
    enablement
    displayCategories {
      all { value }
      primary { value }
    }
    alexaEnabledMetadata {
      iconId
      isVisible
      category
      capabilities
    }
    legacyIdentifiers {
      dmsIdentifier { deviceType { value { text } } }
      chrsIdentifier { entityId }
    }
    legacyAppliance { applianceId }
  }
}
"""

QUERY_DEVICE_FEATURES = """
fragment EndpointFeatures on Endpoint {
  endpointId: id
  features {
    name
    instance
    properties {
      name
      type
      accuracy
      error { type message }
      __typename
      ... on Illuminance {
        illuminanceValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on Reachability {
        reachabilityStatusValue
        timeOfSample
        timeOfLastChange
      }
      ... on DetectionState {
        detectionStateValue
        timeOfSample
        timeOfLastChange
      }
      ... on TemperatureSensor {
        name
        value {
          value
          scale
        }
        timeOfSample
        timeOfLastChange
      }
      ... on RangeValue {
        rangeValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on ToggleState {
        toggleStateValue
        timeOfSample
        timeOfLastChange
      }
      ... on Power {
        powerStateValue
        timeOfSample
        timeOfLastChange
      }
      ... on Brightness {
        brightnessStateValue
        timeOfSample
        timeOfLastChange
      }
      ... on Color {
        colorStateValue { hue saturation brightness }
        timeOfSample
        timeOfLastChange
      }
      ... on DetectionSensitivity {
        detectionSensitivityValue
        timeOfSample
        timeOfLastChange
      }
      ... on EnablementState {
        enablementStateValue
        timeOfSample
        timeOfLastChange
      }
      ... on DetectionRange {
        detectionRangeValue
        timeOfSample
        timeOfLastChange
      }
      ... on DetectionTechnology {
        detectionTechnologyValue
        timeOfSample
        timeOfLastChange
      }
      ... on Mode {
        modeValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on ThermostatMode {
        thermostatModeValue
        timeOfSample
        timeOfLastChange
      }
      ... on Setpoint {
        value { value scale }
        deviceNativeScaleValue
        timeOfSample
        timeOfLastChange
      }
      ... on HvacCoolerStage {
        coolerStageValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on HvacPrimaryHeaterStage {
        primaryHeaterStageValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on HvacFanStage {
        fanStageValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on ThermostatScheduleScheduleEnabled {
        thermostatScheduleScheduleEnabledValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on ThermostatScheduleAdaptiveRecoveryEnabled {
        thermostatScheduleAdaptiveRecoveryEnabledValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on ThermostatScheduleLastActivityType {
        thermostatScheduleLastActivityTypeValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on AdaptiveRecoveryStatus {
        adaptiveRecoveryStatusValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on ThermostatConfigurationSetupState {
        thermostatSetupStateValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on ThermostatConfigurationTemperatureScale {
        thermostatTemperatureScaleValue { value }
        timeOfSample
        timeOfLastChange
      }
      ... on ThermostatConfigurationAllowedTemperatureRange {
        thermostatAllowedTemperatureRangeValue {
          heating {
            minimum { value scale }
            maximum { value scale }
          }
          cooling {
            minimum { value scale }
            maximum { value scale }
          }
        }
        timeOfSample
        timeOfLastChange
      }
    }
    operations { name }
    configuration {
      __typename
      ... on ModeConfiguration {
        friendlyName { value { text } }
        order
        modeOptions {
          value
          modeResources {
            friendlyName { value { text } }
          }
        }
      }
      ... on RangeConfiguration {
        friendlyName { value { text } }
        supportedRange {
          minimumValue
          maximumValue
          precision
        }
        unitOfMeasure { value { text } }
        presets {
          rangeValue
          presetResources {
            friendlyName { value { text } }
          }
        }
      }
      ... on ThermostatConfiguration {
        supportedModes
      }
      ... on ThermostatConfigurationConfiguration {
        supportedResetStates { value }
        componentConfigurationConstraints {
          supportedTerminals {
            name
            purpose
          }
          maximumStages {
            heating
            cooling
            combined
          }
          supportedSwitchOverTypes
          lockoutTemperature {
            heating {
              minimum { value scale }
              maximum { value scale }
            }
            cooling {
              minimum { value scale }
              maximum { value scale }
            }
            increment { value scale }
          }
        }
        requiredSetupInformation
        supportedTemperatureScales
        safetyTemperatures {
          heating {
            minimum { value scale }
            maximum { value scale }
          }
          cooling {
            minimum { value scale }
            maximum { value scale }
          }
        }
        minimumSetpointDifferential { value scale }
      }
      ... on ThermostatScheduleConfiguration {
        supportedFanModes
        supportsAdaptiveRecovery
        maxEntryPerDay
      }
      ... on ToggleConfiguration {
        friendlyName { value { text } }
      }
      ... on GenericConfiguration {
        genericValue
      }
    }
  }
}


query getEndpointFeatures($endpointIds: [String]!) {
  listEndpoints(
    listEndpointsInput: {
      latencyTolerance: LOW,
      endpointIds: $endpointIds,
      includeHouseholdDevices: true
    }
  ) {
    endpoints {
      ...EndpointFeatures
    }
  }
}
"""

QUERY_POLLED_SENSOR_STATE = """
fragment EndpointState on Endpoint {
  endpointId: id
  features {
    name
    instance
    properties {
      ... on Illuminance {
        name
        error { type message }
        illuminanceValue { value }
        timeOfSample
      }
      ... on Reachability {
        name
        error { type message }
        reachabilityStatusValue
        timeOfSample
      }
      ... on DetectionState {
        name
        error { type message }
        detectionStateValue
        timeOfSample
      }
      ... on HvacCoolerStage {
        name
        error { type message }
        coolerStageValue { value }
        timeOfSample
      }
      ... on HvacPrimaryHeaterStage {
        name
        error { type message }
        primaryHeaterStageValue { value }
        timeOfSample
      }
      ... on HvacFanStage {
        name
        error { type message }
        fanStageValue { value }
        timeOfSample
      }
    }
  }
}


query getPolledSensorState($endpointIds: [String]!) {
  listEndpoints(
    listEndpointsInput: {
      latencyTolerance: LOW,
      endpointIds: $endpointIds,
      includeHouseholdDevices: true
    }
  ) {
    endpoints {
      ...EndpointState
    }
  }
}
"""

MUTATION_SET_ENDPOINT_FEATURES = """
mutation setEndpointFeatures(
  $setEndpointFeaturesInput: SetEndpointFeaturesInput!
) {
  setEndpointFeatures(setEndpointFeaturesInput: $setEndpointFeaturesInput) {
    featureControlResponses {
      endpointId
      featureName
      instance
      featureOperationName
      code
      responsePayload {
        type
        ... on AnswerGeneratedForSessionResponse {
          sessionId
          sessionDomain
          answer {
            format
            value
          }
        }
        ... on SessionDisconnectedResponse {
          sessionId
          sessionDomain
        }
      }
    }
    errors {
      endpointId
      featureName
      instance
      featureOperationName
      code
      message
    }
  }
}
"""
