private import MOSAICO::*;
private import ScalarValues::*;

package SequentialInsteadParallelWorkflow {
    action def ProcessRequest {
        solutionAgent : SolutionAgent;

        action collectRequest : Step {
            agent = solutionAgent;
        }
        action verifyRequest : Step {
            out attribute isValid : Boolean;
            agent = solutionAgent;
        }
        action rejectRequest : Step {
            agent = solutionAgent;
        }
        action handlePayment : Step {
            agent = solutionAgent;
        }
        action scheduleShipment : Step {
            agent = solutionAgent;
        }
        action notifyCustomer : Step {
            agent = solutionAgent;
        }

        first start then collectRequest;
        first collectRequest then verifyRequest;

        decide validityDecision;
        first verifyRequest then validityDecision;
        first validityDecision;
            if verifyRequest.isValid then handlePayment;
            else rejectRequest;
        first rejectRequest then done;
        first handlePayment then scheduleShipment;
        first scheduleShipment then notifyCustomer;
        first notifyCustomer then done;
    }
}
